"""Slide-out menu (☰ drawer): grouped navigation with live badges, jump-to filter, quick actions, quick add,
recent chats, theme switch, data-saved indicator, Lock Screen and Logout."""
import html as _html
from datetime import datetime

import streamlit as st
import streamlit.components.v1 as components

from auth_utils import has_permission
from history_utils import delete_session, list_sessions, load_messages, rename_session, set_pinned
from settings_utils import get_settings, save_user_settings
from theme_utils import PALETTES
from web_tools import get_weather_data

CHAT_MODES = ("Realtime", "Text Chat")

# (group title, [(mode key, icon, label, permission or None)])
GROUPS = [
    ("TALK", [("Realtime", "🌐", "Realtime Orb", None), ("Text Chat", "💬", "Text Chat", "chat")]),
    ("STUDY", [("Study Hub", "📚", "Study Hub", "study"), ("Syllabus", "📖", "My Syllabus", "study"), ("Time Table", "📅", "Time Table", "tasks")]),
    ("TOOLS", [("Action Hub", "🛠️", "Action Hub", "chat"), ("Gallery", "🖼️", "Gallery", "image"), ("Device Control", "🖥️", "Device Control", "chat"),
               ("My Data", "💾", "My Data · chats · backup", None)]),
    ("SYSTEM", [("Control Panel", "🎛️", "Control Panel", None), ("Soul", "🧬", "Soul & Memory", None), ("Security", "🔐", "Security · face · keys", None), ("Owner Vault", "👑", "Owner Vault · all users", "owner"), ("Admin Dashboard", "🛡️", "Admin Dashboard", "admin")]),
]
NAV = [n for _g, items in GROUPS for n in items]


@st.cache_data(ttl=900, show_spinner=False)
def cached_weather(city):
    return get_weather_data(city)


# ---------- callbacks (run before the next script pass) ----------
def go(mode):
    st.session_state.mode = mode


def reset_chat_state():
    """Empties the on-screen chat WITHOUT changing the page (used after deleting chats)."""
    st.session_state.session_id = None
    st.session_state.messages = []
    st.session_state.pending_intent = None
    st.session_state.email_draft = None


def new_chat():
    reset_chat_state()
    if st.session_state.get("mode") not in CHAT_MODES:
        st.session_state.mode = "Text Chat"


def clear_chat():
    """Clears the SCREEN only. The permanent .txt log and saved chats are untouched."""
    st.session_state.messages = []
    st.session_state.session_id = None
    st.session_state.pending_intent = None
    st.session_state.email_draft = None


def load_session(sid):
    st.session_state.messages = load_messages(sid, st.session_state.current_user)
    st.session_state.session_id = sid
    st.session_state.mode = "Text Chat"


def delete_session_cb(sid):
    delete_session(sid, st.session_state.current_user)
    if st.session_state.get("session_id") == sid:
        reset_chat_state()
    st.toast("Chat deleted 🗑️")


def rename_cb(sid):
    rename_session(sid, st.session_state.current_user, st.session_state.get(f"rn_{sid}", ""))


def pin_cb(sid, flag):
    set_pinned(sid, st.session_state.current_user, flag)


def _is_owner(user):
    try:
        from owner_utils import is_owner
        return is_owner(user)
    except Exception:
        return False


def _act(action, detail=""):
    try:
        from owner_utils import log_activity
        log_activity(st.session_state.get("current_user", ""), action, detail)
    except Exception:
        pass


def _beat():
    try:
        import soul_utils
        soul_utils.update_heartbeat(st.session_state.get("current_user", ""))
    except Exception:
        pass


def _lock():
    _act("lock_screen")
    _beat()
    st.session_state.locked = True


def _logout():
    _act("logout")
    _beat()
    st.session_state.update(authenticated=False, locked=False, is_admin=False, current_user="", role="guest",
                            messages=[], session_id=None, mode="Realtime", pending_intent=None)


def _next_theme():
    s = dict(get_settings())
    names = list(PALETTES)
    s["theme"] = names[(names.index(s["theme"]) + 1) % len(names)] if s["theme"] in names else names[0]
    st.session_state.settings = s
    save_user_settings(st.session_state.current_user, s)


def _quick_task():
    from time_utils import add_task
    txt = st.session_state.get("qa_text", "").strip()
    if txt:
        add_task(st.session_state.current_user, txt)
        st.session_state.qa_text = ""
        st.toast("Task added ✅")


def _quick_note():
    import study_utils as su
    txt = st.session_state.get("qa_text", "").strip()
    if txt:
        user = st.session_state.current_user
        d = su.load(user)
        d["notes"].insert(0, {"title": f"Quick note {datetime.now():%d %b %H:%M}", "date": datetime.now().strftime("%Y-%m-%d"), "body": txt})
        su.save(user, d)
        st.session_state.qa_text = ""
        st.toast("Saved to Smart Notes 📝")


# ---------- live badges (cached a few seconds) ----------
def _short(text):
    import exam_utils
    return exam_utils._strip_emoji(text).split(" - ")[0].strip()[:30]


@st.cache_data(ttl=20, show_spinner=False)
def _badges(user):
    b, nxt, timeline = {}, "", []
    try:
        import exam_utils
        import gallery_utils
        import syllabus_utils
        n = len(syllabus_utils.pairs(user))
        b["Syllabus"] = n or ""
        b["Study Hub"] = len(exam_utils.upcoming(user, 30)) or ""
        now = datetime.now()
        cur = now.hour * 60 + now.minute
        items = [i for i in exam_utils.day_items(user) if exam_utils._mins(i["t"]) >= cur]
        b["Time Table"] = len([i for i in items if i["kind"] == "study"]) or ""
        timeline = [(exam_utils._mins(i["t"]), exam_utils._hm(i["t"]), _short(i["text"]), exam_utils._mins(i["end"]) if i.get("end") else None)
                    for i in exam_utils.day_items(user)]
        b["Gallery"] = len(gallery_utils.list_images(user)) or ""
        b["My Data"] = len(list_sessions(user, 500)) or ""
    except Exception:
        pass
    return b, nxt, timeline


_CLOSE_ON_PICK = """
<script>
(function(){const w=window.parent,d=w.document; if(w.__jvMenu) return; w.__jvMenu=true;
 d.addEventListener('click',e=>{ if(w.innerWidth>=900) return;
   const l=e.target.closest('[class*="st-key-nav_"] button, [class*="st-key-rc_"] button, [class*="st-key-newchat"] button'); if(!l) return;
   setTimeout(()=>{const b=d.querySelector('[data-testid="stSidebarCollapseButton"] button')||d.querySelector('[data-testid="stSidebarCollapseButton"]'); if(b) b.click();},280);});})();
</script>"""


def _now_card(timeline):
    """'What should I be doing right now' from today's timetable - 12-hour clock."""
    from time_utils import now_ist
    n = now_ist()
    cur = n.hour * 60 + n.minute
    if not timeline:
        return ""
    past = [x for x in timeline if x[0] <= cur]
    nxt = next((x for x in timeline if x[0] > cur), None)
    if past:
        start, label, act, end = past[-1]
        if end is not None and cur >= end:                    # that block is over -> free until the next item
            act, label, start, end = "Free time", n.strftime("%I:%M %p").lstrip("0"), end, (nxt[0] if nxt else end + 30)
        span_end = end if end else (nxt[0] if nxt else start + 60)
    else:
        start, label, act, span_end = timeline[0][0] - 60, "Early", "Rest before your day", timeline[0][0]
    pct = max(0, min(100, int(100 * (cur - start) / max(1, span_end - start))))
    return (f'<div class="jv-now"><small>NOW</small><b><span class="t">{_html.escape(label)}</span> · {_html.escape(act)}</b>'
            f'<div class="jv-now-bar"><i style="width:{pct}%"></i></div></div>')


_SIDEBAR_CSS = """<style>
/* ===== professional side menu ===== */
[data-testid="stSidebar"]{border-right:1px solid var(--j-border)}
[data-testid="stSidebar"] ::-webkit-scrollbar{width:6px}[data-testid="stSidebar"] ::-webkit-scrollbar-thumb{background:rgba(var(--j-glow),.25);border-radius:6px}
.jv-brand{display:flex;align-items:center;gap:.7rem;padding:.2rem .1rem .9rem;margin-bottom:.7rem;border-bottom:1px solid var(--j-border)}
.jv-brand-logo{display:grid;place-items:center;width:38px;height:38px;border-radius:11px;font-size:1.15rem;color:#111;background:linear-gradient(135deg,var(--j-accent),var(--j-accent2));box-shadow:0 0 18px rgba(var(--j-glow),.45)}
.jv-brand b{display:block;font-family:'Chakra Petch',sans-serif;letter-spacing:.22em;font-size:1.05rem;color:var(--j-text)}
.jv-brand small{display:block;color:var(--j-muted);font-size:.62rem;letter-spacing:.16em;margin-top:.05rem}
.jv-live{display:inline-block;width:7px;height:7px;border-radius:50%;background:#3ddc84;margin:0 .3rem 0 .1rem;box-shadow:0 0 8px #3ddc84;animation:jv-blink 2s ease-in-out infinite}
@keyframes jv-blink{50%{opacity:.35}}
.jv-usercard{position:relative;display:flex;align-items:center;gap:.7rem;padding:.65rem .8rem;border-radius:14px;border:1px solid var(--j-border);
  background:linear-gradient(135deg,rgba(var(--j-glow),.10),rgba(255,255,255,.02));transition:border-color .2s,transform .2s}
.jv-usercard:hover{border-color:var(--j-accent)}
.jv-avatar{position:relative}
.jv-avatar:after{content:"";position:absolute;right:-1px;bottom:-1px;width:11px;height:11px;border-radius:50%;background:#3ddc84;border:2px solid var(--j-bg)}
.jv-usercard small{display:inline-block;margin-top:.15rem;padding:0 .5rem;border-radius:20px;font-size:.62rem;letter-spacing:.08em;color:var(--j-accent);border:1px solid var(--j-border);text-transform:uppercase}
.st-key-newchat button{margin:.5rem 0 .2rem;border-radius:12px!important;font-weight:600!important;letter-spacing:.04em;box-shadow:0 6px 18px rgba(var(--j-glow),.25)!important;transition:transform .15s,box-shadow .2s!important}
.st-key-newchat button:hover{transform:translateY(-1px);box-shadow:0 10px 24px rgba(var(--j-glow),.4)!important}
/* navigation: smooth hover slide, glowing active page */
.st-key-sidenav .stButton>button{border-radius:10px!important;transition:background .18s,transform .18s,border-color .18s,padding .18s!important}
.st-key-sidenav .stButton>button:hover{transform:translateX(3px)!important;border-left-color:rgba(var(--j-glow),.6)!important}
.st-key-sidenav .stButton>button[kind="primary"],.st-key-sidenav [data-testid="stBaseButton-primary"]{background:linear-gradient(90deg,rgba(var(--j-glow),.20),rgba(var(--j-glow),.04))!important;
  border-left:3px solid var(--j-accent)!important;color:var(--j-text)!important;box-shadow:inset 0 0 0 1px rgba(var(--j-glow),.18)!important}
.jv-navgrp{margin:.9rem 0 .25rem .2rem!important;font-weight:600}
/* recent chats */
.jv-recent{display:flex;justify-content:space-between;align-items:center;font-size:.66rem;letter-spacing:.18em;color:var(--j-muted);margin:1rem .2rem .3rem;font-weight:600}
.jv-recent i{font-style:normal;letter-spacing:0;background:rgba(var(--j-glow),.15);color:var(--j-accent);border-radius:20px;padding:0 .5rem}
[class*="st-key-rcrow_"]{border-radius:10px;transition:background .15s}
[class*="st-key-rcrow_"]:hover{background:rgba(var(--j-glow),.07)}
[class*="st-key-rcrow_"] .stButton>button{justify-content:flex-start!important;text-align:left!important;border:0!important;background:transparent!important;font-size:.84rem!important;min-height:2.1rem!important;padding:.2rem .5rem!important}
[class*="st-key-rcrow_"] .stButton>button p{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;text-align:left;font-weight:400!important}
[class*="st-key-rcd_"] button{opacity:0;transition:opacity .15s;color:var(--j-muted)!important}
[class*="st-key-rcrow_"]:hover [class*="st-key-rcd_"] button{opacity:1}
.st-key-rc_manage button{border:0!important;background:transparent!important;color:var(--j-accent)!important;font-size:.78rem!important;justify-content:flex-start!important}
/* footer */
.st-key-side_bottom{margin-top:.9rem;padding-top:.7rem;border-top:1px solid var(--j-border)}
.st-key-side_bottom .stButton>button{border-radius:10px!important;font-size:.85rem!important;transition:background .15s,transform .15s!important}
.st-key-side_bottom .stButton>button:hover{transform:translateY(-1px)}
</style>"""


def _ago(iso):
    try:
        secs = (datetime.now() - datetime.fromisoformat(str(iso)[:19])).total_seconds()
    except Exception:
        return ""
    return "now" if secs < 90 else f"{int(secs // 60)}m" if secs < 3600 else f"{int(secs // 3600)}h" if secs < 86400 else f"{int(secs // 86400)}d"


def render_sidebar_menu():
    role = st.session_state.get("role", "normal user")
    user = st.session_state.current_user
    if st.session_state.get("mode") not in [n[0] for n in NAV]:
        st.session_state.mode = "Realtime"
    badges, _nxt, timeline = _badges(user)
    owner = _is_owner(user)
    if owner:                                        # owner badge: how much other people did today
        try:
            from owner_utils import read_activity
            today = datetime.now().strftime("%Y-%m-%d")
            n_other = sum(1 for a in read_activity(None, 800) if a["ts"].startswith(today) and a["user"] != user)
            badges = dict(badges)
            if n_other:
                badges["Owner Vault"] = f"{n_other} today"
        except Exception:
            pass

    with st.sidebar:
        st.markdown(_SIDEBAR_CSS, unsafe_allow_html=True)
        st.markdown('<div class="jv-brand"><div class="jv-brand-logo">⚡</div><div><b>JARVIS</b><small>AI CORE · <i class="jv-live"></i>ONLINE</small></div></div>',
                    unsafe_allow_html=True)
        try:
            from study_utils import streak_info
            streak = streak_info(user)[0]
        except Exception:
            streak = 0
        st.markdown(f'<div class="jv-usercard"><div class="jv-avatar"><div class="jv-avatar-in">{_html.escape(user[:1].upper())}</div></div>'
                    f'<div><b>{_html.escape(user)}</b><br><small>{"👑 owner" if owner else _html.escape(role)}</small></div>'
                    f'<span class="jv-pill" style="margin-left:auto">🔥 {streak}</span></div>', unsafe_allow_html=True)
        st.markdown(_now_card(timeline), unsafe_allow_html=True)
        st.button("＋  New chat", key="newchat", on_click=new_chat, use_container_width=True, type="primary")

        with st.container(key="sidenav"):
            for title, items in GROUPS:
                vis = [i for i in items if i[3] is None or (owner if i[3] == "owner" else has_permission(role, i[3]))]
                if not vis:
                    continue
                st.markdown(f'<div class="jv-navgrp">{title}</div>', unsafe_allow_html=True)
                for mode, icon, label, _p in vis:
                    badge = f"  ·  {badges[mode]}" if badges.get(mode) else ""
                    st.button(f"{icon}  {label}{badge}", key=f"nav_{mode}", on_click=go, args=(mode,), use_container_width=True,
                              type="primary" if st.session_state.mode == mode else "secondary")

        recent = list_sessions(user, 6)
        st.markdown(f'<div class="jv-recent">RECENT CHATS<i>{len(recent)}</i></div>', unsafe_allow_html=True)
        if not recent:
            st.caption("Your chats will appear here.")
        for s_ in recent:
            with st.container(key=f"rcrow_{s_['id']}"):
                r1, r2 = st.columns([8, 1.3])
                active = st.session_state.get("session_id") == s_["id"]
                r1.button(("📌 " if s_["pinned"] else "💬 ") + s_["title"][:34] + f"  ·  {_ago(s_['updated'])}", key=f"rc_{s_['id']}", on_click=load_session,
                          args=(s_["id"],), use_container_width=True, type="primary" if active else "secondary")
                r2.button("✕", key=f"rcd_{s_['id']}", on_click=delete_session_cb, args=(s_["id"],), help="Delete this chat")
        if recent:
            st.button("All chats →", on_click=go, args=("My Data",), key="rc_manage", use_container_width=True)

        with st.container(key="side_bottom"):
            b1, b2 = st.columns(2)
            b1.button("🔒 Lock", on_click=_lock, key="btn_lock", use_container_width=True)
            b2.button("🚪 Logout", on_click=_logout, key="btn_logout", use_container_width=True)
        components.html(_CLOSE_ON_PICK, height=0)   # on phones the drawer closes after you pick a page
