"""📦 JSON vault - every user's data as readable JSON files, saved forever in your PRIVATE GitHub repo.

    vault/<User>/chat.<User>.json        every chat session + every message
    vault/<User>/voice.<User>.json       Realtime Orb voice conversations
    vault/<User>/syllabus.<User>.json    + exams, study_plan, notes, flashcards, quizzes, study_log, daily_routine ...
    vault/<User>/tasks.<User>.json       + reminders, memory (facts Jarvis learned), settings, profile, models3d, gallery, activity
    vault/_owner/users.index.json        owner-only overview, plus activity.all.json and audit.all.json

One git commit per change, so GitHub keeps the full history of every edit and deletion. Uses the same private repo as Cloud sync
(GITHUB_SYNC_TOKEN + GITHUB_SYNC_REPO). It REFUSES to upload if that repo is public.
Passwords, API keys and face data are never written to the vault (they stay in the encrypted backup only).
"""
import glob
import hashlib
import threading
import json
import os
import time
import urllib.error

import cloud_sync
from auth_utils import load_users, read_audit_log
from data_paths import DATA_DIR

VAULT = (os.environ.get("JARVIS_VAULT_DIR") or "vault").strip("/")
API = cloud_sync.API


def _safe(name):
    return "".join(c for c in name if c.isalnum() or c in "_-") or "user"


def _read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _read_text(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception:
        return ""


# ----------------------------------------------------------------- what goes in the vault
def user_package(user):
    """{filename: json-able} for ONE user. No timestamps inside, so an unchanged file never produces a new commit."""
    safe, files = _safe(user), {}

    def put(kind, obj):
        files[f"{kind}.{safe}.json"] = obj

    try:                                                   # chats
        import history_utils as hu
        sessions = []
        for s in hu.list_sessions(user, 1000000):
            sessions.append({**s, "messages": hu.load_messages(s["id"], user)})
        sessions.sort(key=lambda s: s["created"])
        put("chat", {"user": user, "sessions": sessions})
    except Exception as e:
        put("chat", {"user": user, "error": str(e)[:120]})
    try:                                                   # voice (Realtime Orb)
        import transcript_utils as tlog
        put("voice", {"user": user, "lines": _read_text(tlog.orb_log_path(user)).splitlines()})
        put("textlog", {"user": user, "lines": _read_text(tlog.log_path(user)).splitlines()})
    except Exception:
        pass
    for p in sorted(glob.glob(os.path.join(DATA_DIR, "users", safe, "*.json"))):      # syllabus, exams, notes, flashcards, plans, logs...
        d = _read_json(p)
        if d is not None and os.path.basename(p) != "face_template.enc":
            put(os.path.basename(p)[:-5], d)
    rec = dict(load_users().get(user, {}))
    rec.pop("password", None)                                                          # NEVER export password hashes
    put("profile", rec)
    put("settings", (_read_json(os.path.join(DATA_DIR, "user_settings.json"), {}) or {}).get(user, {}))
    put("tasks", (_read_json(os.path.join(DATA_DIR, "tasks.json"), {}) or {}).get(user, []))
    put("reminders", (_read_json(os.path.join(DATA_DIR, "reminders.json"), {}) or {}).get(user, []))
    put("memory", (_read_json(os.path.join(DATA_DIR, "memory_facts.json"), {}) or {}).get(user, []))
    put("feedback", [f for f in (_read_json(os.path.join(DATA_DIR, "feedback.json"), []) or []) if isinstance(f, dict) and f.get("user") == user])
    try:
        import model3d_utils
        put("models3d", [{"file": it["file"], "prompt": it["prompt"], "created": it["created"], "scene": it["scene"]} for it in model3d_utils.list_scenes(user)])
    except Exception:
        pass
    try:
        import soul_utils
        put("soul", {n: soul_utils.read(n, user) for n in ("USER.md", "Learnings.md", "Heartbeat.md")})
    except Exception:
        pass
    put("library3d", _read_json(os.path.join(DATA_DIR, "library3d", safe, "library.json"), []))
    put("gallery", _read_json(os.path.join(DATA_DIR, "gallery", safe, "index.json"), []))
    try:
        import owner_utils
        put("activity", {"activity": owner_utils.read_activity(user, 100000), "audit": owner_utils.read_audit(user, 100000)})
    except Exception:
        pass
    return files


def _dump(obj):
    return json.dumps(obj, indent=1, ensure_ascii=False, sort_keys=True).encode("utf-8")


def build_vault():
    """{repo path: bytes} for every user + the owner overview."""
    out, index = {}, []
    for user in load_users():
        pkg = user_package(user)
        for fn, obj in pkg.items():
            out[f"{VAULT}/{_safe(user)}/{fn}"] = _dump(obj)
        chats = pkg.get(f"chat.{_safe(user)}.json", {}).get("sessions", [])
        index.append({"user": user, "role": load_users()[user].get("role", ""), "chats": len(chats),
                      "messages": sum(len(s["messages"]) for s in chats), "files": sorted(pkg)})
    out[f"{VAULT}/_owner/users.index.json"] = _dump(index)
    try:
        import soul_utils
        out[f"{VAULT}/_owner/soul.json"] = _dump({n: soul_utils.read(n) for n in ("SOUL.md", "identity.md")})
    except Exception:
        pass
    try:
        import owner_utils
        out[f"{VAULT}/_owner/activity.all.json"] = _dump(owner_utils.read_activity(None, 1000000))
    except Exception:
        pass
    out[f"{VAULT}/_owner/audit.all.json"] = _dump(read_audit_log(1000000))
    return out


# ----------------------------------------------------------------- GitHub (one commit per sync, deletions included)
def _blob_sha(b):
    return hashlib.sha1(b"blob %d\x00" % len(b) + b).hexdigest()


def _gh(method, repo, path, body=None):
    return json.loads(cloud_sync._call(method, f"{API}/repos/{repo}{path}", body) or b"{}")


def push_vault(force=False):
    """-> (ok, message). Safe to call often: uploads only what changed."""
    if not cloud_sync.configured():
        return False, "Cloud sync is not configured (GITHUB_SYNC_TOKEN / GITHUB_SYNC_REPO)."
    if not cloud_sync._SAFE_TO_PUSH and not force:
        return False, "Waiting until your cloud copy has been checked on this server."
    repo = os.environ["GITHUB_SYNC_REPO"]
    try:
        info = _gh("GET", repo, "")
        if not info.get("private"):
            msg = "Your data repo is PUBLIC - vault upload blocked. Make it private (GitHub → repo → Settings → Danger zone → Change visibility)."
            cloud_sync._save_state(vault_error=msg)
            return False, msg
        branch = info.get("default_branch", "main")
        files = build_vault()
        try:
            tree = _gh("GET", repo, f"/git/trees/{branch}?recursive=1")
        except urllib.error.HTTPError as e:
            if e.code not in (404, 409):
                raise
            _gh("PUT", repo, f"/contents/{VAULT}/README.md", {"message": "Jarvis vault created", "branch": branch,
                "content": __import__("base64").b64encode(b"# Jarvis JSON vault\nPrivate. One folder per user.\n").decode()})
            tree = _gh("GET", repo, f"/git/trees/{branch}?recursive=1")
        existing = {e["path"]: e["sha"] for e in tree.get("tree", []) if e.get("type") == "blob" and e["path"].startswith(VAULT + "/")}
        entries, changed = [], []
        for p, b in sorted(files.items()):
            if existing.get(p) != _blob_sha(b):
                entries.append({"path": p, "mode": "100644", "type": "blob", "content": b.decode("utf-8")})
                changed.append(p)
        removed = [] if tree.get("truncated") else [p for p in existing if p not in files and not p.endswith("README.md")]
        if removed and not force and len(removed) > max(5, len(existing) // 2):
            removed = []                                   # looks like a wipe, not a normal delete - keep everything
        for p in removed:
            entries.append({"path": p, "mode": "100644", "type": "blob", "sha": None})
        if not entries:
            cloud_sync._save_state(vault_error="", vault_ok=time.time())
            return True, f"Vault is up to date ({len(files)} files)."
        ref = _gh("GET", repo, f"/git/ref/heads/{branch}")["object"]["sha"]
        base = _gh("GET", repo, f"/git/commits/{ref}")["tree"]["sha"]
        new_tree = _gh("POST", repo, "/git/trees", {"base_tree": base, "tree": entries})["sha"]
        commit = _gh("POST", repo, "/git/commits", {"message": f"Jarvis vault: {len(changed)} changed, {len(removed)} removed", "tree": new_tree, "parents": [ref]})["sha"]
        _gh("PATCH", repo, f"/git/refs/heads/{branch}", {"sha": commit})
        cloud_sync._save_state(vault_error="", vault_ok=time.time(), vault_files=len(files))
        _log_changes(changed)
        return True, f"Uploaded {len(changed)} changed and removed {len(removed)} file(s) - {len(files)} in the vault."
    except Exception as e:
        msg = "Vault upload failed: " + cloud_sync._err(e) if hasattr(cloud_sync, "_err") else f"Vault upload failed: {str(e)[:120]}"
        cloud_sync._save_state(vault_error=msg)
        return False, msg


def _log_changes(paths):
    """Turns 'which files changed' into activity lines, e.g. 'Aayush: syllabus saved'."""
    try:
        import owner_utils
        by_safe = {_safe(u): u for u in load_users()}
        for p in paths:
            parts = p.split("/")
            if len(parts) == 3 and parts[1] in by_safe:
                kind = parts[2].split(".")[0]
                if kind not in ("activity", "textlog"):
                    owner_utils.log_activity(by_safe[parts[1]], "data_saved", kind)
    except Exception:
        pass


def maybe_push_vault(sig, min_interval=300):
    st_ = cloud_sync._state()
    if sig == st_.get("vault_sig") or time.time() - st_.get("vault_last", 0) < min_interval:
        return None
    ok, msg = push_vault()
    cloud_sync._save_state(vault_last=time.time(), **({"vault_sig": sig} if ok else {}))
    return ok, msg


def status_lines():
    st_ = cloud_sync._state()
    n_local = sum(len(f) for _r, _d, f in os.walk(LOCAL_DIR)) if os.path.isdir(LOCAL_DIR) else 0
    out = [f"💾 On this server: `jarvis_data/json_package/` · {n_local} JSON file(s)"]
    out += [("✅" if cloud_sync.configured() else "❌") + " GitHub link " + ("is set up." if cloud_sync.configured() else "is NOT set up (Secrets: GITHUB_SYNC_TOKEN, GITHUB_SYNC_REPO)."),
           f"📁 Folder in your private repo: `{VAULT}/<User>/chat.<User>.json` …"]
    if st_.get("vault_ok"):
        out.append(f"🕒 Last upload: {time.strftime('%d %b %H:%M', time.localtime(st_['vault_ok']))} · {st_.get('vault_files', 0)} files")
    if st_.get("vault_error"):
        out.append("⚠️ " + st_["vault_error"])
    return out


# ----------------------------------------------------------------- local JSON package (on the Streamlit server itself)
LOCAL_DIR = os.path.join(DATA_DIR, "json_package")
_local = {"sig": None, "t": 0.0, "lock": threading.Lock()}


def write_local():
    """Mirrors every user's JSON package into jarvis_data/json_package/<User>/chat.<User>.json ... on the server. -> files written."""
    files = build_vault()
    wanted, written = set(), 0
    for p, b in files.items():
        rel = p[len(VAULT) + 1:]
        target = os.path.join(LOCAL_DIR, rel)
        wanted.add(os.path.normpath(target))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        try:
            if os.path.exists(target) and open(target, "rb").read() == b:
                continue
        except OSError:
            pass
        with open(target + ".tmp", "wb") as f:
            f.write(b)
        os.replace(target + ".tmp", target)
        written += 1
    if load_users():                                          # never prune when there are no accounts (looks like a wipe)
        for root, _d, names in os.walk(LOCAL_DIR):
            for n in names:
                fp = os.path.normpath(os.path.join(root, n))
                if fp not in wanted:
                    os.remove(fp)
    return written


def write_local_async(min_interval=15):
    """Call at the end of every page run: refreshes the JSON package in the background after any add / edit / delete."""
    now = time.time()
    try:
        sig = cloud_sync._signature()
    except Exception:
        return
    if sig == _local["sig"] or now - _local["t"] < min_interval or _local["lock"].locked():
        return
    _local["t"] = now

    def run():
        with _local["lock"]:
            try:
                write_local()
                _local["sig"] = sig
            except Exception:
                pass
    threading.Thread(target=run, daemon=True, name="jarvis-json-package").start()
