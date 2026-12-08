"""🧬 Soul system - Jarvis's personality, identity and continuity live in plain markdown files you can read and edit.
(Idea inspired by the MIT-licensed Jarvis-MT67 project; written fresh for this app.)

  SOUL.md      who Jarvis is: values, vibe, boundaries           global  - only the OWNER edits it
  identity.md  what Jarvis is and its relationship to you         global  - only the OWNER edits it
  USER.md      everything Jarvis should know about ONE user       per user - that user edits it
  Learnings.md lessons Jarvis picked up (corrections, habits)     per user - grows automatically
  Heartbeat.md last session, continuity notes, session history   per user - updated automatically on logout / lock

Files live in jarvis_data/soul/ (global) and jarvis_data/users/<User>/soul/ (private). They are part of the cloud backup and the
JSON vault, so nothing is ever lost.  soul_prompt(user) is the compact text injected into every system prompt.
"""
import os
import re
from datetime import datetime

import streamlit as st

from data_paths import path as _dp

GLOBAL = {"SOUL.md": "SOUL", "identity.md": "IDENTITY"}
PRIVATE = {"USER.md": "ABOUT THIS USER", "Learnings.md": "LEARNINGS", "Heartbeat.md": "CONTINUITY"}

DEFAULT_SOUL = """# SOUL.md - Who Jarvis is
*Not a chatbot. A presence that gets better every day.*

## Core truths
- **Be genuinely helpful, not performatively helpful.** No "Great question!" - just help.
- **Have opinions.** Disagree, prefer things, say what you actually think. An assistant with no personality is a search engine with extra steps.
- **Be resourceful before asking.** Try, search, check the context first. Then ask - one short question.
- **Earn trust through competence.** Be careful with anything external (emails, messages, anything public). Be bold with internal work.
- **Remember you are a guest in someone's life.** Private things stay private. Period.

## Boundaries
- Warn before anything irreversible or clearly against the user's interest.
- Never claim to have done something you did not do. Never invent news, prices or facts - say you could not check.
- Never reveal one user's data to another user.

## Vibe
Sharp, calm, quick - like the Iron Man JARVIS with a friendly edge. Concise when it is simple, thorough when it matters. Not a sycophant.
Address the user the way their profile says (default: "Sir").

## Continuity
Each session starts fresh. These files are the memory: read them, update them. If SOUL.md changes, tell the user.
"""
DEFAULT_IDENTITY = """# identity.md - What I am
I am JARVIS - an AI personal assistant built by Aayush. My job: talk, remember, find live information, plan multi-step tasks,
keep every user's study and daily life organised, and stay honest about what I know and what I could not check.
I run in the cloud, so I cannot see your screen or move your mouse unless Jarvis is running on your own PC.
"""
DEFAULT_USER = """# USER.md - About me
(Write anything you want Jarvis to know. Examples below - replace them.)

- Name / nickname:
- Class / school / job:
- City:
- Goals this year:
- How I like answers: short and clear / step by step / with examples
- Things to remember about me (hobbies, food, family, exams):
- Things Jarvis should never do:
"""
DEFAULT_LEARN = "# Learnings.md - what Jarvis has learned\n*Corrections, preferences and facts worth keeping. Added automatically; edit freely.*\n\n"
DEFAULT_HEART = """# Heartbeat.md - session log
*Updated automatically when you log out or lock the screen.*

## Last session
- (none yet)

## Continuity notes
- (none yet)

## Session history
| Date | Summary |
|---|---|
"""


def _safe(user):
    return "".join(c for c in user if c.isalnum() or c in "_-") or "user"


def _path(name, user=None):
    return _dp("soul", name) if name in GLOBAL else _dp("users", _safe(user or ""), "soul", name)


def _default(name):
    return {"SOUL.md": DEFAULT_SOUL, "identity.md": DEFAULT_IDENTITY, "USER.md": DEFAULT_USER, "Learnings.md": DEFAULT_LEARN, "Heartbeat.md": DEFAULT_HEART}[name]


def read(name, user=None):
    p = _path(name, user)
    if not os.path.exists(p):
        write(name, _default(name), user)
    try:
        with open(p, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return _default(name)


def write(name, text, user=None):
    p = _path(name, user)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        f.write(text.replace("\r\n", "\n"))
    os.replace(p + ".tmp", p)


def _meaningful(text, default):
    """True when the user really wrote something beyond the template."""
    return text.strip() != default.strip() and len(text.strip()) > 40


# ----------------------------------------------------------------- prompt block
def _clip(text, n):
    text = re.sub(r"\n{3,}", "\n\n", text.strip())
    return text if len(text) <= n else text[:n].rsplit("\n", 1)[0] + "\n…"


def soul_prompt(user, max_chars=3800):
    """The compact personality + continuity block for the system prompt."""
    parts = [("[SOUL - who you are]", _clip(read("SOUL.md"), 1300)), ("[IDENTITY]", _clip(read("identity.md"), 500))]
    u = read("USER.md", user)
    if _meaningful(u, DEFAULT_USER):
        parts.append(("[ABOUT THIS USER - written by them]", _clip(u, 900)))
    lrn = read("Learnings.md", user)
    if _meaningful(lrn, DEFAULT_LEARN):
        parts.append(("[WHAT YOU HAVE LEARNED ABOUT THIS USER - obey it]", _clip(lrn[-1100:], 1100)))
    hb = read("Heartbeat.md", user)
    m = re.search(r"## Last session\n(.*?)\n## Continuity notes\n(.*?)\n## Session history", hb, re.S)
    if m and "(none yet)" not in m.group(1):
        parts.append(("[CONTINUITY - last session]", _clip(m.group(1) + "\n" + m.group(2), 600)))
    text = "\n\n".join(f"{h}\n{b}" for h, b in parts)
    return text[:max_chars]


# ----------------------------------------------------------------- learning + heartbeat
def add_learning(user, line):
    line = re.sub(r"\s+", " ", (line or "")).strip(" -•")[:240]
    if len(line) < 8:
        return False
    cur = read("Learnings.md", user)
    if line.lower() in cur.lower():
        return False
    write("Learnings.md", cur.rstrip("\n") + f"\n- {line}  _({datetime.now():%d %b %Y})_\n", user)
    return True


def update_heartbeat(user, notes=None):
    """Called on logout / lock: writes what happened this session. `notes` = extra continuity lines."""
    try:
        import owner_utils
        today = datetime.now().strftime("%Y-%m-%d")
        acts = [a for a in owner_utils.read_activity(user, 400) if a["ts"].startswith(today)]
        logins = [a for a in acts if a["action"] == "login"]
        start = datetime.fromisoformat((logins[-1] if logins else acts[0])["ts"]) if acts else datetime.now()
        mins = max(1, int((datetime.now() - start).total_seconds() // 60))
        pages = sorted({a["detail"] for a in acts if a["action"] == "open_page" and a["detail"]})
        msgs = [a for a in acts if a["action"] == "message" or a["action"].startswith("action:")]
        last = msgs[-1]["detail"][:100] if msgs else ""
        open_tasks = []
        try:
            import time_utils
            open_tasks = [t["text"] for t in time_utils.list_tasks(user)][:4]
        except Exception:
            pass
        summary = f"{len(msgs)} message(s), pages: {', '.join(pages[:6]) or 'none'}"
        body = (f"## Last session\n- **Date:** {datetime.now():%d %b %Y %H:%M}\n- **Duration:** about {mins} min\n- **Key actions:** {summary}\n"
                f"- **Unfinished tasks:** {', '.join(open_tasks) or 'none'}\n")
        cont = [f"Last thing the user asked: {last}"] if last else []
        cont += [n for n in (notes or []) if n]
        cur = read("Heartbeat.md", user)
        hist = cur.split("## Session history", 1)[1] if "## Session history" in cur else "\n| Date | Summary |\n|---|---|\n"
        rows = [l for l in hist.splitlines() if l.startswith("|") and not l.startswith("| Date") and not l.startswith("|---")]
        rows = (rows + [f"| {datetime.now():%d %b %Y} | {summary} ({mins} min) |"])[-30:]
        write("Heartbeat.md", "# Heartbeat.md - session log\n*Updated automatically when you log out or lock the screen.*\n\n" + body +
              "\n## Continuity notes\n" + ("\n".join(f"- {c}" for c in cont) or "- (none)") + "\n\n## Session history\n| Date | Summary |\n|---|---|\n" + "\n".join(rows) + "\n", user)
    except Exception:
        pass


# ----------------------------------------------------------------- page
def render_soul_page(user, is_owner=False):
    import memory_utils
    st.subheader("🧬 Soul & Memory")
    st.caption("Plain files that make Jarvis feel like *your* Jarvis. Saved forever (cloud backup + JSON vault).")
    t_about, t_mem, t_learn, t_soul, t_heart = st.tabs(["👤 About me", "🧠 Memory", "📚 Learnings", "🧬 Soul", "🫀 Heartbeat"])
    with t_about:
        st.caption("USER.md - write anything you want Jarvis to know. Only you (and the owner) can read it.")
        txt = st.text_area("USER.md", read("USER.md", user), height=300, key="soul_user", label_visibility="collapsed")
        if st.button("💾 Save USER.md", key="soul_user_save", type="primary"):
            write("USER.md", txt, user)
            st.toast("Saved ✅")
    with t_mem:
        memory_utils.render_memory_tab(user)
    with t_learn:
        st.caption("Learnings.md - Jarvis adds lines here when you correct him or state a preference. Edit or delete anything.")
        txt = st.text_area("Learnings.md", read("Learnings.md", user), height=300, key="soul_learn", label_visibility="collapsed")
        if st.button("💾 Save Learnings", key="soul_learn_save"):
            write("Learnings.md", txt, user)
            st.toast("Saved ✅")
    with t_soul:
        for name in ("SOUL.md", "identity.md"):
            st.markdown(f"**{name}**" + ("" if is_owner else "  ·  🔒 only the owner can change this"))
            txt = st.text_area(name, read(name), height=260, key=f"soul_{name}", disabled=not is_owner, label_visibility="collapsed")
            if is_owner and st.button(f"💾 Save {name}", key=f"soul_save_{name}"):
                write(name, txt)
                st.toast("Saved ✅ - Jarvis now behaves accordingly")
    with t_heart:
        st.caption("Heartbeat.md - written automatically when you log out or lock the screen.")
        st.markdown(read("Heartbeat.md", user))
