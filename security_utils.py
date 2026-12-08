"""🔐 Security page: Face unlock · API keys · Auto-lock · "Is everything saved?" health check."""
import os
import time

import streamlit as st

import cloud_sync
import data_utils
import face_unlock
import secret_store
from data_paths import DATA_DIR

try:
    from crypto_utils import encryption_active
except Exception:
    def encryption_active():
        return False


def _ok(flag, good, bad):
    (st.success if flag else st.warning)(good if flag else bad)


def render_health():
    st.markdown("#### 🩺 Is everything saved?")
    files, total = data_utils.folder_stats()
    st.caption(f"{files} files · {total // 1024} KB in `jarvis_data/` on this server")

    _ok(encryption_active(), "Encryption is active (chats, API keys and face data are encrypted).",
        "Encryption is OFF - run `pip install cryptography`.")
    _ok(bool(os.environ.get("JARVIS_ENCRYPTION_KEY")), "JARVIS_ENCRYPTION_KEY is set, so saved data stays readable after a restart.",
        "JARVIS_ENCRYPTION_KEY is NOT set. On a free host the key file is wiped on restart, and old encrypted chats and API keys become unreadable. "
        "Open My Data → Cloud sync → Generate a key, then add it to Secrets.")

    if not cloud_sync.configured():
        st.error("☁️ Cloud backup is not set up. A free host WILL erase your data when it restarts. "
                 "Add GITHUB_SYNC_TOKEN and GITHUB_SYNC_REPO to Secrets (My Data → Cloud sync explains how).")
    else:
        ok, msg = cloud_sync.check()
        (st.success if ok else st.error)("☁️ " + msg)
        stt = cloud_sync._state()
        waiting = cloud_sync._signature() != stt.get("sig")
        if not cloud_sync._SAFE_TO_PUSH:
            st.warning("Uploads are paused until your cloud copy has been checked on this server (this protects it from being overwritten). Reload the page.")
        elif waiting:
            st.info("⏳ Changes are waiting to upload (this happens automatically within about 20 seconds of any change, including deletions).")
        else:
            st.success("✅ Everything on this server is backed up to your private repo.")
        if stt.get("last_push"):
            st.caption(f"Last upload: {time.strftime('%d %b %H:%M', time.localtime(stt['last_push']))} · {stt.get('size', 0) // 1024} KB")
        if st.button("⬆️ Back up right now", key="sec_sync", type="primary"):
            ok2, m2 = cloud_sync.push()
            (st.success if ok2 else st.error)(m2)
    st.caption("Saved in the backup: chats, study data, tasks, reminders, timetable, accounts, settings, API keys, face data, 3D models. "
               "Not in the backup unless JARVIS_SYNC_IMAGES=1: generated images and syllabus photos.")


def render_internet_check():
    import web_tools
    st.markdown("#### 🌐 Is Jarvis really online?")
    st.caption("Tests every news / search / weather source Jarvis uses. If DuckDuckGo and Bing are red (common on free hosting), add a free "
               "TAVILY_API_KEY (tavily.com) in Control Panel → API Keys - then news and search are always fresh.")
    if st.button("▶ Run internet check", type="primary", key="net_check"):
        with st.spinner("Testing…"):
            res = web_tools.web_status()
        for name, ok, ms, note in res:
            (st.success if ok else st.error)(f"{'✅' if ok else '❌'} **{name}** · {ms} ms · {note}")
        good = sum(1 for r in res if r[1])
        st.info(f"{good} of {len(res)} sources work. Jarvis needs at least ONE news source and ONE search source to stay up to date.")
    import os
    st.caption("Optional keys: TAVILY_API_KEY " + ("✅ set" if os.environ.get("TAVILY_API_KEY") else "➖ not set") + " · BRAVE_API_KEY "
               + ("✅ set" if os.environ.get("BRAVE_API_KEY") else "➖ not set") + " · MODEL3D_API_TOKEN " + ("✅ set" if os.environ.get("MODEL3D_API_TOKEN") else "➖ not set (needed only for downloads)"))


def render_security_page(user, is_admin=False):
    st.subheader("🔐 Security · Face unlock · API keys")
    import owner_utils
    owner = owner_utils.is_owner(user)
    names = ["🙂 Face unlock", "⏲️ Auto-lock"] + (["🔑 API keys", "🩺 Is it saved?", "🌐 Internet check"] if owner else [])
    tabs = st.tabs(names)
    t_face, t_lock = tabs[0], tabs[1]
    t_keys, t_health, t_net = (tabs[2], tabs[3], tabs[4]) if owner else (None, None, None)
    with t_face:
        face_unlock.render_face_settings(user)
    if owner:
      with t_keys:
          st.caption("Keys entered in Control Panel → API Keys are saved here automatically too, so you only enter them once.")
          secret_store.render_api_key_manager(can_edit=True)
          if not is_admin:
              st.info("Only admins can add or remove API keys.")
          st.caption("GITHUB_SYNC_TOKEN, GITHUB_SYNC_REPO and JARVIS_ENCRYPTION_KEY are the only 3 that must stay in Streamlit Secrets.")
    with t_lock:
        cur = face_unlock.get_autolock(user)
        new = st.select_slider("Lock the screen after this many idle minutes (0 = never)", [0, 1, 2, 5, 10, 15, 30, 60], value=cur if cur in (0, 1, 2, 5, 10, 15, 30, 60) else 10)
        if new != cur:
            face_unlock.set_autolock(user, new)
            st.toast(f"Auto-lock set to {new} min" if new else "Auto-lock off")
        st.caption("'Idle' means no clicks or typing on the page. Face unlock (if set up) or your passcode brings it back.")
    if owner:
        with t_health:
            render_health()
    if owner:
        with t_net:
            render_internet_check()
