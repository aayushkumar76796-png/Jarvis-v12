"""👑 OWNER - the one person (you) who can see everyone's data and activity. No other admin, no other user.

  * owner = JARVIS_OWNER (Secret / env) if set, otherwise the built-in first admin ("Aayush").
  * log_activity(user, action, detail)  -> one line per thing anybody does (login, page opened, message sent, image made...)
  * render_owner_vault(user)            -> the owner-only page: users, activity feed, every chat, every file, export, GitHub JSON status
Everybody else only ever sees their OWN data.
"""
import json
import os
import zipfile
import io
from datetime import datetime

import streamlit as st

from auth_utils import DEFAULT_ADMIN, load_users, normalize_role, read_audit_log
from data_paths import path as _dp

ACTIVITY_FILE = _dp("activity.jsonl")


def owner_name():
    return (os.environ.get("JARVIS_OWNER") or DEFAULT_ADMIN).strip()


def is_owner(user):
    """True only for the owner account (and only while it is still an admin)."""
    if not user or user.strip().lower() != owner_name().lower():
        return False
    for name, rec in load_users().items():
        if name.lower() == user.strip().lower():
            return normalize_role(rec.get("role")) == "admin"
    return False


# ----------------------------------------------------------------- activity
def log_activity(user, action, detail=""):
    """Appends one line. Never raises - logging must never break the app."""
    try:
        with open(ACTIVITY_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": datetime.now().isoformat(timespec="seconds"), "user": user, "action": action,
                                "detail": str(detail)[:300]}, ensure_ascii=False) + "\n")
    except Exception:
        pass


def read_activity(user=None, limit=1000):
    rows = []
    try:
        with open(ACTIVITY_FILE, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                if user is None or r.get("user") == user:
                    rows.append(r)
    except FileNotFoundError:
        pass
    return rows[-limit:]


def read_audit(user=None, limit=1000):
    rows = [r for r in read_audit_log(100000) if user is None or r.get("user") == user]
    return rows[-limit:]


# ----------------------------------------------------------------- page
def _summary():
    import history_utils as hu
    out = []
    for name, rec in load_users().items():
        sess = hu.list_sessions(name, 100000)
        n_msg = sum(len(hu.load_messages(s["id"], name)) for s in sess)
        acts = read_activity(name, 100000)
        logins = [r for r in read_audit(name, 100000) if r.get("event") in ("login_ok", "face_login")]
        out.append({"User": name, "Role": rec.get("role", "normal user"), "Email": rec.get("email", ""), "Chats": len(sess), "Messages": n_msg,
                    "Activities": len(acts), "Last login": logins[-1]["ts"] if logins else "-", "Last activity": acts[-1]["ts"] if acts else "-"})
    return out


def render_owner_vault(user):
    if not is_owner(user):
        st.error("🔒 This page is only for the owner.")
        return
    import history_utils as hu
    import vault_sync
    st.subheader("👑 Owner Vault")
    st.caption("Only you can see this. Every user's chats, files and activity - also saved as readable JSON in your private GitHub repo.")
    t_users, t_act, t_chat, t_files, t_export = st.tabs(["👥 Users", "🕒 Activity", "💬 Chats", "📁 Files", "⬇️ JSON · GitHub"])
    names = list(load_users())

    with t_users:
        st.dataframe(_summary(), hide_index=True, use_container_width=True)

    with t_act:
        who = st.selectbox("User", ["Everyone"] + names, key="ov_act_user")
        rows = read_activity(None if who == "Everyone" else who, 3000)
        aud = read_audit(None if who == "Everyone" else who, 3000)
        feed = sorted([{"When": r["ts"], "User": r.get("user", ""), "What": r["action"], "Detail": r.get("detail", "")} for r in rows] +
                      [{"When": r["ts"], "User": r.get("user", ""), "What": "audit: " + r.get("event", ""), "Detail": r.get("detail", "")} for r in aud],
                      key=lambda x: x["When"], reverse=True)
        q = st.text_input("Filter (word in action or detail)", key="ov_act_q").strip().lower()
        if q:
            feed = [r for r in feed if q in (r["What"] + " " + r["Detail"]).lower()]
        st.caption(f"{len(feed)} event(s)")
        st.dataframe(feed[:1500], hide_index=True, use_container_width=True)

    with t_chat:
        who = st.selectbox("User", names, key="ov_chat_user")
        sess = hu.list_sessions(who, 100000)
        if not sess:
            st.info("No chats for this user.")
        else:
            pick = st.selectbox("Chat", sess, format_func=lambda s: f"{s['updated'][:16]} · {s['title'][:60]}", key="ov_chat_pick")
            for m in hu.load_messages(pick["id"], who):
                with st.chat_message("user" if m["role"] == "user" else "assistant"):
                    st.markdown(m["content"])
                    st.caption(m.get("ts", ""))

    with t_files:
        who = st.selectbox("User", names, key="ov_file_user")
        pkg = vault_sync.user_package(who)
        pick = st.selectbox("File", list(pkg), key="ov_file_pick")
        body = json.dumps(pkg[pick], indent=1, ensure_ascii=False, sort_keys=True)
        st.download_button("⬇️ Download this file", body.encode("utf-8"), pick, "application/json", key="ov_file_dl")
        st.code(body[:12000] + ("\n… (truncated - download for the rest)" if len(body) > 12000 else ""), language="json")

    with t_export:
        st.markdown("**GitHub JSON vault**")
        for line in vault_sync.status_lines():
            st.write(line)
        if st.button("⬆️ Upload everything to GitHub now", type="primary", key="ov_push"):
            with st.spinner("Uploading…"):
                ok, msg = vault_sync.push_vault(force=True)
            (st.success if ok else st.error)(msg)
        files = vault_sync.build_vault()
        st.caption(f"{len(files)} JSON file(s) in the vault, e.g. `{next(iter(sorted(files)), '')}`")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for p, b in files.items():
                z.writestr(p, b)
        st.download_button("⬇️ Download ALL users' data (zip of JSON)", buf.getvalue(), f"jarvis_vault_{datetime.now():%Y%m%d}.zip", "application/zip",
                           key="ov_zip", use_container_width=True)
