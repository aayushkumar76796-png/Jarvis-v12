"""Control Panel, chat manager and danger zone.   (Stand-in written to match Jarvis.py's calls - replace with your original if you find it.)"""
import os
import shutil

import streamlit as st

import env_utils
import history_utils as hu
from auth_utils import add_or_update_detailed_user, audit_log, change_password, has_permission, load_users, verify_user
from data_paths import DATA_DIR
from settings_utils import DEFAULTS, ENDPOINTS, TTS_ENGINES, VOICE_PREFS, save_user_settings
from sidebar_utils import load_session, reset_chat_state


def _me():
    return st.session_state.get("current_user", "")


def _save(s):
    save_user_settings(_me(), s)
    st.session_state.settings = s


# ============================================================ chats
def render_chats_manager():
    user = _me()
    st.markdown("#### 💬 My chats")
    q = st.text_input("🔎 Search my chats", key="cm_q", placeholder="type a word…")
    rows = hu.search_sessions(user, q) if q.strip() else hu.list_sessions(user, 200)
    if not rows:
        st.info("No chats yet." if not q else "Nothing found.")
    for r in rows:
        sid, title = r["id"], r["title"]
        a, b, c, d, e = st.columns([5, 1, 1, 1, 1])
        a.markdown(f"{'📌 ' if r.get('pinned') else ''}**{title[:60]}**  \n<small>{str(r.get('updated', ''))[:16]}</small>", unsafe_allow_html=True)
        if b.button("📂", key=f"cm_open_{sid}", help="Open this chat"):
            load_session(sid)
            st.session_state.mode = "Text Chat"
            st.rerun()
        if c.button("📌", key=f"cm_pin_{sid}", help="Pin / unpin"):
            hu.set_pinned(sid, user, not r.get("pinned"))
            st.rerun()
        with d.popover("✏️"):
            new = st.text_input("New title", value=title, key=f"cm_rn_{sid}")
            if st.button("Save title", key=f"cm_rns_{sid}"):
                hu.rename_session(sid, user, new.strip() or title)
                st.rerun()
        if e.button("🗑", key=f"cm_del_{sid}", help="Delete this chat"):
            hu.delete_session(sid, user)
            if st.session_state.get("session_id") == sid:
                reset_chat_state()
            st.rerun()
    if rows:
        st.divider()
        x1, x2 = st.columns(2)
        x1.download_button("⬇️ Export ALL chats (JSON)", hu.export_all_json(user), "jarvis_chats.json", "application/json", use_container_width=True)
        x2.download_button("⬇️ Export ALL chats (Markdown)", hu.export_all_markdown(user), "jarvis_chats.md", "text/markdown", use_container_width=True)


# ============================================================ danger zone
def _confirmed(key):
    return st.text_input("Type DELETE to confirm", key=key).strip() == "DELETE"


def render_danger_zone():
    user = _me()
    st.markdown("#### 🧨 Danger zone")
    st.warning("These cannot be undone. Cloud backup copies the deletion too, within about 20 seconds - the previous snapshot stays in your repo for one more backup.")
    with st.expander("Delete ALL my chats"):
        if _confirmed("dz_chats") and st.button("🗑 Delete all my chats", key="dz_chats_go"):
            hu.delete_all_sessions(user)
            reset_chat_state()
            audit_log("delete_all_chats", user=user)
            st.success("All chats deleted.")
            st.rerun()
    with st.expander("Delete my study data (syllabus, exams, flashcards, notes)"):
        if _confirmed("dz_study") and st.button("🗑 Delete my study data", key="dz_study_go"):
            safe = "".join(c for c in user if c.isalnum() or c in "_-")
            shutil.rmtree(os.path.join(DATA_DIR, "users", safe), ignore_errors=True)
            audit_log("delete_study_data", user=user)
            st.success("Study data deleted.")
            st.rerun()
    with st.expander("Reset my settings to defaults"):
        if _confirmed("dz_set") and st.button("↩️ Reset settings", key="dz_set_go"):
            _save(dict(DEFAULTS))
            st.success("Settings reset.")
            st.rerun()


# ============================================================ control panel
def _tab_account(user, s):
    users = load_users()
    u = users.get(user, {})
    with st.form("cp_account"):
        name = st.text_input("Name", u.get("name", user))
        title = st.selectbox("Call me", ["Sir", "Name"], index=0 if u.get("title_pref", "Sir") == "Sir" else 1)
        school = st.text_input("School", u.get("school", "Aayush Technology High"))
        klass = st.text_input("Class", str(u.get("class", "10")))
        email = st.text_input("Email", u.get("email", ""))
        phone = st.text_input("Phone", u.get("phone", ""))
        if st.form_submit_button("💾 Save profile", type="primary"):
            add_or_update_detailed_user(user, u.get("password", ""), u.get("role", "normal user"),
                                        {"name": name, "title_pref": title, "school": school, "class": klass, "email": email, "phone": phone})
            st.success("Saved.")
            st.rerun()
    with st.form("cp_pass"):
        st.markdown("**Change passcode**")
        old, new, new2 = st.text_input("Current passcode", type="password"), st.text_input("New passcode", type="password"), st.text_input("Repeat new passcode", type="password")
        if st.form_submit_button("🔑 Change passcode"):
            if not verify_user(user, old)[0]:
                st.error("Current passcode is wrong.")
            elif len(new) < 6 or new != new2:
                st.error("Use at least 6 characters, typed the same twice.")
            else:
                change_password(user, new)
                st.success("Passcode changed.")


def _tab_assistant(s):
    with st.form("cp_ai"):
        eps = list(ENDPOINTS)
        s["endpoint"] = st.selectbox("AI provider", eps, index=eps.index(s["endpoint"]) if s["endpoint"] in eps else 0)
        models = ENDPOINTS[s["endpoint"]]["models"] or [s["model"]]
        s["model"] = st.selectbox("Model", models, index=models.index(s["model"]) if s["model"] in models else 0)
        s["custom_model"] = st.text_input("Custom model name (optional)", s.get("custom_model", ""))
        s["custom_base_url"] = st.text_input("Custom base URL (for provider = Custom)", s.get("custom_base_url", ""))
        s["temperature"] = st.slider("Creativity", 0.0, 1.2, float(s["temperature"]), 0.05)
        s["memory_window"] = st.slider("Messages Jarvis remembers in a chat", 2, 40, int(s["memory_window"]))
        s["agent_mode"] = st.selectbox("Smart tools (agent)", ["Auto", "Always", "Off"], index=["Auto", "Always", "Off"].index(s.get("agent_mode", "Auto")))
        s["web_mode"] = st.selectbox("Internet", ["Smart", "Always", "Off"], index=["Smart", "Always", "Off"].index(s.get("web_mode", "Smart")) if s.get("web_mode") in ("Smart", "Always", "Off") else 0)
        s["web_search"] = st.checkbox("Allow web search", s["web_search"])
        s["long_term_recall"] = st.checkbox("Remember things from old chats", s["long_term_recall"])
        s["learn_facts"] = st.checkbox("Learn facts about me from chats", s["learn_facts"])
        s["auto_open_links"] = st.checkbox("Open links / apps when I ask", s["auto_open_links"])
        if st.form_submit_button("💾 Save", type="primary"):
            _save(s)
            st.success("Saved.")
            st.rerun()


def _tab_voice(s):
    import speech_utils as sp
    with st.form("cp_voice"):
        s["tts_enabled"] = st.checkbox("Jarvis speaks answers", s["tts_enabled"])
        s["tts_engine"] = st.selectbox("Voice engine", TTS_ENGINES, index=TTS_ENGINES.index(s["tts_engine"]) if s["tts_engine"] in TTS_ENGINES else 0)
        s["tts_voice_pref"] = st.selectbox("Voice style", VOICE_PREFS, index=VOICE_PREFS.index(s["tts_voice_pref"]) if s["tts_voice_pref"] in VOICE_PREFS else 0)
        s["tts_rate"] = st.slider("Speed", 0.6, 1.6, float(s["tts_rate"]), 0.05)
        s["tts_pitch"] = st.slider("Pitch", 0.5, 1.5, float(s["tts_pitch"]), 0.05)
        s["tts_volume"] = st.slider("Volume", 0.0, 1.0, float(s["tts_volume"]), 0.05)
        s["eleven_voice_id"] = st.text_input("ElevenLabs voice ID", s.get("eleven_voice_id", ""))
        s["eleven_model"] = st.text_input("ElevenLabs model", s.get("eleven_model", "eleven_flash_v2_5"))
        s["eleven_stability"] = st.slider("ElevenLabs stability", 0.0, 1.0, float(s["eleven_stability"]), 0.05)
        s["eleven_similarity"] = st.slider("ElevenLabs similarity", 0.0, 1.0, float(s["eleven_similarity"]), 0.05)
        s["stt_lang"] = st.text_input("Speech recognition language", s["stt_lang"])
        s["wake_word"] = st.checkbox("Wake word", s["wake_word"])
        s["wake_phrase"] = st.text_input("Wake phrase", s["wake_phrase"])
        s["clap_enabled"] = st.checkbox("Double-clap trigger", s["clap_enabled"])
        s["clap_command"] = st.text_input("Clap command", s["clap_command"])
        s["clap_sensitivity"] = st.slider("Clap sensitivity", 1, 10, int(s["clap_sensitivity"]))
        s["orb_subtitles"] = st.checkbox("Show subtitles in the Realtime Orb", s["orb_subtitles"])
        if st.form_submit_button("💾 Save", type="primary"):
            _save(s)
            st.success("Saved.")
            st.rerun()
    if st.button("🔊 Test ElevenLabs voice"):
        ok, msg, mp3 = sp.eleven_test(s)
        (st.success if ok else st.error)(msg)
        if mp3:
            st.audio(mp3, format="audio/mp3")


def _tab_look(s):
    import theme_utils
    themes = list(theme_utils.PALETTES)
    orbs = ["Gold", "Cyan", "Violet", "Green", "Red", "White"]
    styles = ["Particle Sphere", "Classic Orb"]
    with st.form("cp_look"):
        s["theme"] = st.selectbox("Theme", themes, index=themes.index(s["theme"]) if s["theme"] in themes else 0)
        s["orb_color"] = st.selectbox("Orb colour", orbs, index=orbs.index(s["orb_color"]) if s["orb_color"] in orbs else 0)
        s["orb_style"] = st.selectbox("Orb style", styles, index=styles.index(s["orb_style"]) if s["orb_style"] in styles else 0)
        s["image_style"] = st.selectbox("Image style", ["Cinematic", "Realistic", "Anime", "Sketch", "3D render", "Minimal"],
                                        index=["Cinematic", "Realistic", "Anime", "Sketch", "3D render", "Minimal"].index(s["image_style"]) if s["image_style"] in ["Cinematic", "Realistic", "Anime", "Sketch", "3D render", "Minimal"] else 0)
        s["image_brand"] = st.checkbox("Put the Jarvis stamp on generated images", s["image_brand"])
        if st.form_submit_button("💾 Save", type="primary"):
            _save(s)
            st.rerun()


def _tab_alerts(user, s):
    import notify_utils as nu
    import email_utils
    with st.form("cp_alerts"):
        s["live_alerts"] = st.checkbox("Live alerts in the app", s["live_alerts"])
        s["weather_city"] = st.text_input("Weather city", s["weather_city"])
        s["email_alerts"] = st.checkbox("📧 Email me reminders, schedule and exam alerts", s["email_alerts"])
        s["alert_email"] = st.text_input("Alert email", s["alert_email"])
        s["email_routine"] = st.checkbox("Email my daily schedule items too", s["email_routine"])
        s["exam_digest_time"] = st.text_input("Daily exam digest time (HH:MM)", s["exam_digest_time"])
        s["ntfy_enabled"] = st.checkbox("📱 Phone push alerts (free, via ntfy)", s["ntfy_enabled"])
        s["ntfy_topic"] = st.text_input("ntfy topic", s["ntfy_topic"])
        s["ntfy_email"] = st.checkbox("Also let ntfy email me", s["ntfy_email"])
        if st.form_submit_button("💾 Save", type="primary"):
            _save(s)
            st.success("Saved.")
            st.rerun()
    c1, c2, c3 = st.columns(3)
    if c1.button("🎲 New secret topic"):
        s["ntfy_topic"] = nu.new_topic(user)
        _save(s)
        st.rerun()
    if s.get("ntfy_topic") and nu.valid_topic(s["ntfy_topic"]):
        st.caption(f"Install the free **ntfy** app and subscribe to: `{s['ntfy_topic']}`")
        if c2.button("📱 Test push"):
            ok = nu.send_ntfy(s["ntfy_topic"], "Jarvis test", "Push alerts work ✅")
            (st.success if ok else st.error)("Sent." if ok else nu.LAST_ERROR)
    if c3.button("📧 Test email") and s.get("alert_email"):
        email_utils.send_reply_email(s["alert_email"], "Jarvis test", "Email alerts work.")
        st.info(email_utils.LAST_STATUS)


def _tab_keys():
    st.caption("Saved once, kept after restarts (encrypted and backed up). Values are never shown in full.")
    for name, why in env_utils.KNOWN_KEYS:
        cur = os.environ.get(name, "")
        a, b = st.columns([3, 2])
        a.markdown(f"**{name}**  \n<small>{why}</small>", unsafe_allow_html=True)
        b.caption(f"now: `{env_utils.mask(cur)}`")
        with st.form(f"cp_key_{name}", clear_on_submit=True):
            v = st.text_input("New value", type="password", key=f"cpv_{name}", label_visibility="collapsed", placeholder=f"paste new {name}")
            if st.form_submit_button("Save") and v.strip():
                env_utils.set_key(name, v.strip())
                st.success("Saved.")
                st.rerun()
    if st.button("🔄 Reload .env"):
        st.info(f"Loaded: {', '.join(env_utils.load_env(override=True)) or 'nothing new'}")
    st.info("GITHUB_SYNC_TOKEN, GITHUB_SYNC_REPO and JARVIS_ENCRYPTION_KEY only work from Streamlit **Secrets** on a hosted app (they are needed before saved data can be restored).")


def render_control_panel():
    user, role = _me(), st.session_state.get("role", "guest")
    s = dict(st.session_state.get("settings", DEFAULTS))
    for k, v in DEFAULTS.items():
        s.setdefault(k, v)
    st.subheader("🎛️ Control Panel")
    names = ["👤 Account", "🤖 Assistant", "🔊 Voice", "🎨 Look", "🔔 Alerts"] + (["🔑 API Keys"] if has_permission(role, "admin") else [])
    tabs = st.tabs(names)
    with tabs[0]:
        _tab_account(user, s)
    with tabs[1]:
        _tab_assistant(s)
    with tabs[2]:
        _tab_voice(s)
    with tabs[3]:
        _tab_look(s)
    with tabs[4]:
        _tab_alerts(user, s)
    if len(tabs) > 5:
        with tabs[5]:
            _tab_keys()
