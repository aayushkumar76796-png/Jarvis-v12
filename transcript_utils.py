"""Permanent, human-readable conversation logs (plain .txt, never deleted by "Clear"):

  chat_logs/<User> chat with Jarvis.txt        everything you type in Text Chat
  chat_logs/<User> orb voice history.txt       everything you say to the Realtime Orb (kept apart: the Orb shows no chat)

Jarvis reads BOTH files to remember you (recent tail + keyword recall).
"""
import os
import re
from datetime import datetime

from data_paths import path as _dp

LOG_DIR = _dp("chat_logs")
_ENTRY_SPLIT = re.compile(r"\n(?=\[\d{4}-\d{2}-\d{2} )")
KINDS = {"chat": "{u} chat with Jarvis.txt", "orb": "{u} orb voice history.txt"}


def _safe(name):
    return "".join(c for c in name if c.isalnum() or c in " _-").strip() or "user"


def log_path(username, kind="chat"):
    os.makedirs(LOG_DIR, exist_ok=True)
    return os.path.join(LOG_DIR, KINDS[kind].format(u=_safe(username)))


def orb_log_path(username):
    return log_path(username, "orb")


def append_turn(username, role, text, kind="chat"):
    who = username if role == "user" else "Jarvis"
    body = (text or "").strip().replace("\r", "")
    try:
        with open(log_path(username, kind), "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {who}: {body}\n\n")
    except Exception:
        pass


def _entries(username, kinds=("chat", "orb")):
    out = []
    for k in kinds:
        p = log_path(username, k)
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    out += [e.strip() for e in _ENTRY_SPLIT.split(f.read()) if e.strip()]
            except Exception:
                pass
    return sorted(out, key=lambda e: e[:21]) if len(kinds) > 1 else out


def read_recent(username, max_chars=2500):
    """Tail of both logs - what you talked about most recently (text or voice)."""
    out, size = [], 0
    for e in reversed(_entries(username)):
        size += len(e)
        if size > max_chars:
            break
        out.append(e[:700])
    return "\n".join(reversed(out))


def recall(username, query, limit=4, skip_recent=6):
    """Keyword search across everything you ever said, ignoring the newest few entries (already in context)."""
    words = {w for w in re.findall(r"[a-zA-Z0-9]{4,}", (query or "").lower())}
    entries = _entries(username)
    if not words or len(entries) <= skip_recent:
        return []
    scored = []
    for i, e in enumerate(entries[:-skip_recent]):
        score = sum(1 for w in words if w in e.lower())
        if score >= 2 or (score == 1 and any(len(w) >= 8 and w in e.lower() for w in words)):
            scored.append((score, i, e[:500]))
    scored.sort(key=lambda x: (-x[0], -x[1]))
    return [e for _, _, e in scored[:limit]]


def stats(username, kind="chat"):
    p = log_path(username, kind)
    return {"entries": len(_entries(username, (kind,))), "bytes": os.path.getsize(p) if os.path.exists(p) else 0}


def read_all_bytes(username, kind="chat"):
    p = log_path(username, kind)
    return open(p, "rb").read() if os.path.exists(p) else b""


def delete_log(username, kind="chat"):
    """Danger Zone only - permanently deletes that .txt."""
    try:
        os.remove(log_path(username, kind))
        return True
    except OSError:
        return False


def import_legacy(username):
    """If an old chat_history_<user>.txt exists and no new log yet, carry it over once."""
    safe = "".join(c for c in username if c.isalnum() or c in "_-")
    old = f"chat_history_{safe}.txt"
    if os.path.exists(old) and not os.path.exists(log_path(username)):
        try:
            for block in open(old, encoding="utf-8").read().split("---MESSAGE_SPLIT---"):
                if ":" in block:
                    role, content = block.strip().split(":", 1)
                    if role.strip().lower() in ("user", "assistant") and content.strip():
                        append_turn(username, role.strip().lower(), content)
        except Exception:
            pass
