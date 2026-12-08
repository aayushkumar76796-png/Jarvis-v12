"""📲 Telegram bridge - talk to Jarvis from your phone anywhere, and get a morning briefing at 8:00 IST.
Setup (2 minutes): Telegram -> @BotFather -> /newbot -> copy the token.  Message your new bot "/id" to see your numeric id.
Secrets / Control Panel -> API Keys:  TELEGRAM_BOT_TOKEN, TELEGRAM_ALLOWED_USER (your id)  [optional: TELEGRAM_JARVIS_USER = which Jarvis account]
Only the allowed id is ever answered (everyone else gets nothing, except /id which just shows them their own number).
Needs Jarvis to be awake: always on Oracle / your PC; on Streamlit Cloud it works while the app is awake.
Chats are saved like normal chats (a "📲 Telegram" chat in Recent chats, in the JSON vault, with the memory + soul files applied)."""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from data_paths import path as _dp

IST = timezone(timedelta(hours=5, minutes=30))
STATE = _dp("telegram_state.json")
_started, _lock = False, threading.Lock()
LAST_ERROR = ""


def token():
    return os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()


def allowed_id():
    v = os.environ.get("TELEGRAM_ALLOWED_USER", "").strip()
    return int(v) if v.lstrip("-").isdigit() else None


def configured():
    return bool(token())


def jarvis_user():
    try:
        import owner_utils
        return os.environ.get("TELEGRAM_JARVIS_USER", "").strip() or owner_utils.owner_name()
    except Exception:
        return os.environ.get("TELEGRAM_JARVIS_USER", "Aayush")


def _tg(method, params=None, timeout=35):
    req = urllib.request.Request(f"https://api.telegram.org/bot{token()}/{method}", data=json.dumps(params or {}).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "ignore"))


def send(chat_id, text):
    for i in range(0, max(len(text), 1), 3800):                       # Telegram limit is 4096 characters
        try:
            _tg("sendMessage", {"chat_id": chat_id, "text": text[i:i + 3800], "disable_web_page_preview": True})
        except Exception:
            pass


def _state():
    try:
        return json.load(open(STATE, encoding="utf-8"))
    except Exception:
        return {}


def _save(**kw):
    s = _state()
    s.update(kw)
    json.dump(s, open(STATE, "w", encoding="utf-8"))


# ----------------------------------------------------------------- the brain (no Streamlit session needed)
def _session(user):
    import history_utils as hu
    for s in hu.list_sessions(user, 300):
        if s["title"] == "📲 Telegram":
            return s["id"]
    return hu.create_session(user, "📲 Telegram")


def jarvis_reply(user, text):
    import history_utils as hu
    import flight_utils, memory_utils, owner_utils, planner_utils, soul_utils, web_tools as w
    import settings_utils as su
    owner_utils.log_activity(user, "telegram", text[:160])
    cmd = memory_utils.handle_command(user, text)
    if cmd:
        return cmd
    if re.search(r"\bflights?\b", text, re.I) and re.search(r"\b(to|from)\b", text, re.I):
        return flight_utils.build(text)["reply"]
    s = su.load_user_settings(user)
    client, model = su.get_client(s, os.environ.get("GROQ_API_KEY", "")), su.active_model(s)
    now = datetime.now(IST)
    ctx, extra = "", ""
    if text.strip().lower() in ("/brief", "/briefing"):
        return morning_briefing(user)
    if text.strip().lower().startswith("/weather"):
        ctx += "[Weather]\n" + str(w.get_weather_data(text.partition(" ")[2].strip() or s.get("weather_city", "Bengaluru")).get("short")) + "\n"
        text = "Tell me the weather."
    if text.strip().lower().startswith("/news") or re.search(r"\b(news|headlines?|happening)\b", text, re.I):
        items = w.get_news(re.sub(r"(?i)/news|news|headlines?|today|latest|the|what'?s|happening|about", " ", text).strip(), 8)
        ctx += (f"[LIVE NEWS fetched {now:%d %b %Y %H:%M} IST]\n" + w.format_news(items) + "\n") if items else "[LIVE NEWS: none could be fetched - say so, do not invent]\n"
    elif planner_utils.wants_plan(text):
        c, _src, _steps, _rec = planner_utils.run(client, model, user, planner_utils.goal_of(text), s.get("weather_city", "Bengaluru"))
        ctx += c
    elif w.should_search(text, s.get("web_mode", "Smart")):
        res = w.search_web(text, 4)
        ctx += ("[LIVE WEB RESULTS]\n" + "\n".join(f"- {r['title']}: {r['snippet']}" for r in res) + "\n") if res else \
            "[LIVE WEB: nothing could be fetched - say so, do not answer current events from memory]\n"
    system = (f"You are Jarvis talking over Telegram (keep answers short, plain text, no markdown tables). Now: {now:%A %d %B %Y, %I:%M %p} IST. "
              f"Your training memory is OLD; use live results given below for anything current.\n\n{soul_utils.soul_prompt(user)}\n\n{memory_utils.recall_block(user, text)}")
    sid = _session(user)
    hist = [{"role": m["role"], "content": m["content"]} for m in hu.load_messages(sid, user)[-8:]]
    r = client.chat.completions.create(model=model, temperature=s.get("temperature", 0.5), max_tokens=900,
                                       messages=[{"role": "system", "content": system}] + hist + [{"role": "user", "content": (ctx + "\n" + text).strip()}])
    reply = (r.choices[0].message.content or "").strip() or "…"
    hu.append_message(sid, "user", text)
    hu.append_message(sid, "assistant", reply)
    memory_utils.extract_async(client, model, user, text, reply)
    return reply


def morning_briefing(user):
    import web_tools as w
    import settings_utils as su
    s = su.load_user_settings(user)
    now = datetime.now(IST)
    lines = [f"☀️ Good morning, Sir. {now:%A %d %B %Y}"]
    wx = w.get_weather_data(s.get("weather_city", "Bengaluru"))
    lines.append(f"🌤 {wx['city']}: {wx['short']}" if wx.get("ok") else "🌤 Weather is unavailable right now.")
    try:
        import time_utils
        tasks = [t["text"] for t in time_utils.list_tasks(user)][:6]
        lines.append("✅ Tasks: " + ("; ".join(tasks) if tasks else "none pending"))
    except Exception:
        pass
    items = w.get_news("", 5)
    lines.append("📰 Headlines:\n" + (w.format_news(items) if items else "unavailable right now"))
    return "\n".join(lines)


# ----------------------------------------------------------------- the polling thread
def _handle(upd):
    msg = upd.get("message") or {}
    text, frm, chat = (msg.get("text") or "").strip(), (msg.get("from") or {}).get("id"), (msg.get("chat") or {}).get("id")
    if not text or chat is None:
        return
    if text.lower().startswith("/id"):
        send(chat, f"Your Telegram id is {frm}. Put it in TELEGRAM_ALLOWED_USER to let Jarvis answer you.")
        return
    if allowed_id() is None or frm != allowed_id():
        return                                                          # strangers get silence
    if text.lower().startswith("/start"):
        send(chat, "JARVIS online, Sir. Ask me anything - /news, /weather, /brief, /plan <goal>, or 'remember that …'.")
        return
    try:
        send(chat, jarvis_reply(jarvis_user(), text))
    except Exception as e:
        send(chat, f"Sorry Sir, that failed: {str(e)[:120]}")


def _loop():
    global LAST_ERROR
    offset = _state().get("offset", 0)
    while configured():
        try:
            now = datetime.now(IST)
            st_ = _state()
            if allowed_id() and now.hour == 8 and now.minute < 10 and st_.get("brief") != now.strftime("%Y-%m-%d"):
                _save(brief=now.strftime("%Y-%m-%d"))
                send(allowed_id(), morning_briefing(jarvis_user()))
            res = _tg("getUpdates", {"offset": offset, "timeout": 25, "allowed_updates": ["message"]}, timeout=35)
            for upd in res.get("result", []):
                offset = upd["update_id"] + 1
                _save(offset=offset)
                _handle(upd)
            LAST_ERROR = ""
        except urllib.error.HTTPError as e:
            LAST_ERROR = f"Telegram error {e.code}" + (" (another copy of Jarvis is polling this bot)" if e.code == 409 else "")
            time.sleep(30 if e.code == 409 else 10)
        except Exception as e:
            LAST_ERROR = str(e)[:80]
            time.sleep(8)


def ensure_started():
    """Call on every page run; starts ONE background thread."""
    global _started
    if not configured():
        return False
    with _lock:
        if _started and any(t.name == "jarvis-telegram" and t.is_alive() for t in threading.enumerate()):
            return True
        threading.Thread(target=_loop, daemon=True, name="jarvis-telegram").start()
        _started = True
    return True
