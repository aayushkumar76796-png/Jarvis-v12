"""🧠 Long-term structured memory - facts Jarvis keeps about ONE user, as JSON, forever.

    jarvis_data/users/<User>/longterm.json  ->  {"identity": {"name": {"value": "...", "ts": "..."}}, "preferences": {...}, ...}

  * "remember that my maths exam is on 12 Dec"      -> saved   * "forget my maths exam" -> removed   * "what do you know about me?" -> listed
  * After a normal chat turn Jarvis quietly extracts durable facts / corrections in the background (never blocks the reply)
  * recall_block(user, text) puts the relevant memories into the prompt.   Included in the cloud backup and the JSON vault.
"""
import json
import os
import re
import threading
from datetime import datetime

import streamlit as st

from data_paths import path as _dp

CATEGORIES = ["identity", "preferences", "relationships", "projects", "goals", "schedule", "notes"]
_lock = threading.Lock()


def _file(user):
    return _dp("users", "".join(c for c in user if c.isalnum() or c in "_-") or "user", "longterm.json")


def load(user):
    try:
        with open(_file(user), encoding="utf-8") as f:
            d = json.load(f)
        return {c: d.get(c, {}) for c in CATEGORIES} | {k: v for k, v in d.items() if k not in CATEGORIES}
    except Exception:
        return {c: {} for c in CATEGORIES}


def _save(user, d):
    p = _file(user)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, ensure_ascii=False, sort_keys=True)
    os.replace(p + ".tmp", p)


def _slug(key):
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s'-]", "", str(key))).strip().lower()[:60]


def remember(user, category, key, value):
    """-> True when something new / changed was stored."""
    category = category if category in CATEGORIES else "notes"
    key, value = _slug(key), re.sub(r"\s+", " ", str(value)).strip()[:400]
    if not key or not value:
        return False
    with _lock:
        d = load(user)
        old = d.setdefault(category, {}).get(key, {}).get("value")
        if old == value:
            return False
        d[category][key] = {"value": value, "ts": datetime.now().isoformat(timespec="seconds")}
        _save(user, d)
    return True


def forget(user, needle):
    """Removes every memory whose key or value contains the words. -> number removed."""
    words = [w for w in re.findall(r"\w+", needle.lower()) if len(w) > 2]
    if not words:
        return 0
    n = 0
    with _lock:
        d = load(user)
        for cat, items in d.items():
            for k in list(items):
                hay = (k + " " + str(items[k].get("value", ""))).lower()
                if all(w in hay for w in words):
                    del items[k]
                    n += 1
        if n:
            _save(user, d)
    return n


def count(user):
    return sum(len(v) for v in load(user).values())


def recall_block(user, text="", max_chars=1800):
    d = load(user)
    rows = [(c, k, v["value"]) for c, items in d.items() for k, v in items.items()]
    if not rows:
        return ""
    if len(rows) > 24:                                  # many memories: identity + preferences always, the rest by relevance
        words = set(re.findall(r"\w{3,}", (text or "").lower()))
        rows.sort(key=lambda r: (r[0] in ("identity", "preferences"), len(words & set(re.findall(r"\w{3,}", (r[1] + " " + r[2]).lower())))), reverse=True)
        rows = rows[:24]
    out = "[LONG-TERM MEMORY about this user - use it naturally, never recite it]\n" + "\n".join(f"- ({c}) {k}: {v}" for c, k, v in rows)
    return out[:max_chars]


# ----------------------------------------------------------------- commands in chat
def _guess_category(t):
    low = t.lower()
    if re.search(r"\b(exam|test|homework|assignment|deadline|birthday|meeting|tomorrow|on \d)", low):
        return "schedule"
    if re.search(r"\b(my name|i am|i'm|i live|i study|my age|i was born)\b", low):
        return "identity"
    if re.search(r"\b(like|love|prefer|hate|favou?rite|dislike|enjoy)\b", low):
        return "preferences"
    if re.search(r"\b(friend|brother|sister|mom|mother|dad|father|teacher|cousin|uncle|aunt)\b", low):
        return "relationships"
    if re.search(r"\b(project|building|working on|app|startup)\b", low):
        return "projects"
    if re.search(r"\b(goal|want to|aim|dream|plan to|target)\b", low):
        return "goals"
    return "notes"


def handle_command(user, text):
    """'remember ...' / 'forget ...' / 'what do you know about me' -> reply text, or None when it is a normal message."""
    t = (text or "").strip()
    m = re.match(r"(?:please\s+|jarvis[,\s]+)*(?:remember|note down|save in memory|keep in mind)(?:\s+that)?[:,]?\s+(.{4,})", t, re.I)
    if m:
        fact = m.group(1).strip().rstrip(".")
        cat = _guess_category(fact)
        remember(user, cat, " ".join(fact.split()[:7]), fact)
        return f"🧠 Got it, I will remember that ({cat}): *{fact[:140]}*"
    m = re.match(r"(?:please\s+|jarvis[,\s]+)*(?:forget|delete from memory|remove from memory)(?:\s+(?:that|about))?[:,]?\s+(.{3,})", t, re.I)
    if m:
        n = forget(user, m.group(1))
        return f"🧹 Forgotten {n} memory item(s) about “{m.group(1)[:60]}”." if n else f"I have nothing stored about “{m.group(1)[:60]}”."
    if re.match(r"(?:what|tell me what)(?:'s| do you| did you| is)?\s*(?:you\s+)?(?:remember|know)\s+about\s+me", t, re.I):
        d = load(user)
        lines = [f"**{c}**\n" + "\n".join(f"- {k}: {v['value']}" for k, v in items.items()) for c, items in d.items() if items]
        return "🧠 Here is what I remember about you:\n\n" + "\n\n".join(lines) if lines else "I do not have anything stored yet. Say *remember that …* to teach me."
    return None


# ----------------------------------------------------------------- automatic extraction (background)
_PROMPT = ('From this chat turn, extract ONLY durable personal facts the user stated about themselves (name, school, city, family, exams, preferences, goals, '
           'projects) and any correction / style preference about how Jarvis should behave. Ignore questions, small talk and anything temporary. '
           'Reply ONLY JSON: {"save":[{"category":"identity|preferences|relationships|projects|goals|schedule|notes","key":"2-4 words","value":"short fact"}],'
           '"learn":["one short lesson about how to treat this user"]}. Use empty lists when nothing qualifies.')


def extract_async(client, model, user, user_text, reply):
    """Fire-and-forget. Never raises, never delays the answer."""
    if client is None or not model or len(user_text or "") < 20 or user_text.startswith("/") or not re.search(r"\b(i|my|me|mine|we|our|call me|don't|do not|stop|always|never)\b", user_text, re.I):
        return

    def run():
        try:
            r = client.chat.completions.create(model=model, temperature=0, max_tokens=300, response_format={"type": "json_object"},
                                               messages=[{"role": "system", "content": _PROMPT}, {"role": "user", "content": f"USER: {user_text[:600]}\nJARVIS: {(reply or '')[:300]}"}])
            d = json.loads(r.choices[0].message.content or "{}")
            for it in (d.get("save") or [])[:4]:
                if isinstance(it, dict):
                    remember(user, it.get("category", "notes"), it.get("key", ""), it.get("value", ""))
            import soul_utils
            for line in (d.get("learn") or [])[:2]:
                soul_utils.add_learning(user, str(line))
        except Exception:
            pass
    threading.Thread(target=run, daemon=True, name="jarvis-memory").start()


# ----------------------------------------------------------------- page tab
def render_memory_tab(user):
    d = load(user)
    st.caption(f"{count(user)} thing(s) Jarvis remembers about you. Say *remember that …* or *forget …* in chat, or edit here.")
    for cat in CATEGORIES:
        items = d.get(cat, {})
        if not items:
            continue
        st.markdown(f"**{cat.title()}**")
        for k, v in items.items():
            a, b = st.columns([9, 1])
            a.markdown(f"- **{k}** - {v['value']}  \n  <small>{v['ts'][:10]}</small>", unsafe_allow_html=True)
            if b.button("🗑", key=f"mem_del_{cat}_{k}"):
                forget(user, k)
                st.rerun()
    with st.form("mem_add", clear_on_submit=True):
        c1, c2 = st.columns([1, 2])
        cat = c1.selectbox("Category", CATEGORIES)
        key = c2.text_input("Short title", placeholder="maths exam")
        val = st.text_input("What to remember", placeholder="12 Dec, chapters 1-4")
        if st.form_submit_button("➕ Remember", type="primary") and remember(user, cat, key, val):
            st.rerun()
    st.download_button("⬇️ Download my memory (JSON)", json.dumps(d, indent=1, ensure_ascii=False).encode("utf-8"), f"{user}_memory.json", "application/json")
