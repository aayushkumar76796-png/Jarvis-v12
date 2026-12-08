"""Free cloud sync: keeps jarvis_data/ safe in a PRIVATE GitHub repo so hosts that wipe files on restart
(Streamlit Community Cloud, Render, Koyeb, Hugging Face...) never lose your syllabus, exams, notes or chats.

Setup (2 minutes):
  1. github.com -> New repository -> name it jarvis-data -> **Private**.
  2. github.com -> Settings -> Developer settings -> Fine-grained tokens -> only that repo -> Contents: Read and write.
  3. Put in .env / hosting Secrets:   GITHUB_SYNC_TOKEN=...   GITHUB_SYNC_REPO=yourname/jarvis-data
Jarvis then restores your data on start-up when the folder is empty, and pushes changes about every 5 minutes.
Gallery images are skipped unless JARVIS_SYNC_IMAGES=1 (keeps it small). The encryption key is NOT uploaded - set
JARVIS_ENCRYPTION_KEY as a secret instead (My Data -> Cloud sync can generate one).
"""
import base64
import threading
import hashlib
import json
import os
import time
import urllib.error
import urllib.request

import streamlit as st

import data_utils
from data_paths import DATA_DIR, path as _dp

STATE_FILE = _dp("cloud_sync_state.json")
REMOTE_NAME = "jarvis_data_backup.zip"
PREV_NAME = "jarvis_data_backup.prev.zip"
MAX_BYTES = 24 * 1024 * 1024
API = "https://api.github.com"


# SAFETY: never upload until this process KNOWS whether a cloud copy exists. Otherwise a wiped host whose restore failed
# (GitHub down, wrong token...) would start empty and then overwrite your good cloud copy with an empty one.
_SAFE_TO_PUSH = False


def configured():
    return bool(os.environ.get("GITHUB_SYNC_TOKEN") and os.environ.get("GITHUB_SYNC_REPO"))


def _state():
    try:
        return json.load(open(STATE_FILE, encoding="utf-8"))
    except Exception:
        return {}


def _save_state(**kw):
    s = _state()
    s.update(kw)
    json.dump(s, open(STATE_FILE, "w", encoding="utf-8"))


def _call(method, url, body=None, accept="application/vnd.github+json"):
    headers = {"Authorization": f"Bearer {os.environ.get('GITHUB_SYNC_TOKEN', '')}", "Accept": accept, "X-GitHub-Api-Version": "2022-11-28",
               "User-Agent": "jarvis-sync"}
    data = json.dumps(body).encode() if body is not None else None
    if data:
        headers["Content-Type"] = "application/json"
    with urllib.request.urlopen(urllib.request.Request(url, data=data, method=method, headers=headers), timeout=40) as r:
        return r.read()


def _err(e):
    if isinstance(e, urllib.error.HTTPError):
        hint = {401: "token is wrong or expired", 403: "token lacks Contents read/write on that repo", 404: "repo not found (check GITHUB_SYNC_REPO and that the token covers it)"}.get(e.code, "")
        return f"GitHub HTTP {e.code}: {hint}"
    return f"Could not reach GitHub: {str(e)[:100]}"


def check():
    """-> (ok, message)"""
    if not configured():
        return False, "Not configured - set GITHUB_SYNC_TOKEN and GITHUB_SYNC_REPO."
    try:
        info = json.loads(_call("GET", f"{API}/repos/{os.environ['GITHUB_SYNC_REPO']}"))
        warn = "" if info.get("private") else "  ⚠️ This repo is PUBLIC - make it private!"
        return True, f"Connected to {info['full_name']}.{warn}"
    except Exception as e:
        return False, _err(e)


def _snapshot():
    # 3D models are tiny JSON files, so they are ALWAYS backed up. Only the heavy picture folders are optional.
    excl = _skip_dirs()
    return data_utils.backup_zip(include_key=False, exclude=excl)


def push():
    """Uploads the current data. -> (ok, message)"""
    if not configured():
        return False, "Not configured."
    if not _SAFE_TO_PUSH:
        return False, "Not uploading yet: your cloud copy has not been restored on this server, so uploading now could overwrite it."
    repo = os.environ["GITHUB_SYNC_REPO"]
    try:
        sig = _signature()
        blob = _snapshot()
        if len(blob) > MAX_BYTES:
            return False, f"Data is {len(blob) // 1048576} MB - too big for sync (limit 24 MB). Delete big images or keep them out of sync."
        sha = None
        try:
            sha = json.loads(_call("GET", f"{API}/repos/{repo}/contents/{REMOTE_NAME}")).get("sha")
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
        if sha and os.environ.get("JARVIS_KEEP_PREV", "1") == "1":
            try:                                            # copy of the last good snapshot -> jarvis_data_backup.prev.zip
                prev = _call("GET", f"{API}/repos/{repo}/contents/{REMOTE_NAME}", accept="application/vnd.github.raw")
                psha = None
                try:
                    psha = json.loads(_call("GET", f"{API}/repos/{repo}/contents/{PREV_NAME}")).get("sha")
                except urllib.error.HTTPError as pe:
                    if pe.code != 404:
                        raise
                pb = {"message": "Jarvis previous snapshot", "content": base64.b64encode(prev).decode()}
                if psha:
                    pb["sha"] = psha
                _call("PUT", f"{API}/repos/{repo}/contents/{PREV_NAME}", pb)
            except Exception:
                pass                                        # never block the real upload because the extra copy failed
        body = {"message": f"Jarvis sync {time.strftime('%Y-%m-%d %H:%M')}", "content": base64.b64encode(blob).decode()}
        if sha:
            body["sha"] = sha
        _call("PUT", f"{API}/repos/{repo}/contents/{REMOTE_NAME}", body)
        _save_state(last_push=time.time(), size=len(blob), sig=sig)
        return True, f"Synced {len(blob) // 1024} KB to {repo}."
    except Exception as e:
        return False, _err(e)


def pull():
    """Downloads the cloud copy and restores it. -> (ok, message)"""
    global _SAFE_TO_PUSH
    if not configured():
        return False, "Not configured."
    try:
        blob = _call("GET", f"{API}/repos/{os.environ['GITHUB_SYNC_REPO']}/contents/{REMOTE_NAME}", accept="application/vnd.github.raw")
        n, _msgs = data_utils.restore_zip(blob)
        _save_state(last_pull=time.time(), sig=_signature())
        _SAFE_TO_PUSH = True
        return True, f"Restored {n} file(s) from the cloud."
    except urllib.error.HTTPError as e:
        return False, "No cloud copy yet - press Sync now first." if e.code == 404 else _err(e)
    except Exception as e:
        return False, _err(e)


def restore_if_empty():
    """Call once at start-up: a fresh (wiped) host gets your data back before anything is read."""
    global _SAFE_TO_PUSH
    if not configured():
        return None
    if os.path.exists(os.path.join(DATA_DIR, "users.json")):
        _SAFE_TO_PUSH = True                   # local data exists - this is a normal restart, not a wiped host
        return None
    ok, msg = pull()
    if ok or msg.startswith("No cloud copy yet"):
        _SAFE_TO_PUSH = True                   # restored, or the cloud is genuinely empty (first ever run)
    return ok, msg


def _skip_dirs():
    return ("backups", "json_package", "library3d_files") if os.environ.get("JARVIS_SYNC_IMAGES") == "1" else ("backups", "gallery", "syllabus_files", "json_package", "library3d_files")


def _signature():
    """Fingerprint of everything that gets backed up: names + sizes + times. Changes on ADD, EDIT and DELETE."""
    h = hashlib.sha1()
    skip = _skip_dirs()
    for root, dirs, files in os.walk(DATA_DIR):
        dirs[:] = sorted(d for d in dirs if d not in skip)
        for f in sorted(files):
            if f in ("cloud_sync_state.json", "notify_state.json", "face_state.json", "telegram_state.json") or f.endswith((".tmp", ".part")):
                continue
            fp = os.path.join(root, f)
            try:
                stt = os.stat(fp)
                h.update(f"{os.path.relpath(fp, DATA_DIR)}|{stt.st_size}|{int(stt.st_mtime)}\n".encode())
            except OSError:
                pass
    return h.hexdigest()


_push_lock = threading.Lock()


def maybe_push(min_interval=300):
    """Backs up when anything was added, edited or deleted (at most every `min_interval` seconds): the zip AND the readable JSON vault."""
    if not configured() or not _SAFE_TO_PUSH:
        return None
    if not _push_lock.acquire(blocking=False):
        return None
    try:
        st_, sig, res = _state(), _signature(), None
        if time.time() - st_.get("last_push", 0) >= min_interval and sig != st_.get("sig"):
            res = push()
        try:
            import vault_sync
            vault_sync.maybe_push_vault(sig, min_interval)
        except Exception:
            pass
        return res
    finally:
        _push_lock.release()


def push_async(min_interval=20):
    """Call at the end of every page run: uploads in a background thread ~20 s after the last change,
    so nothing you add or delete waits for the 5 minute timer and the page never blocks."""
    if not configured() or not _SAFE_TO_PUSH or _push_lock.locked():
        return
    threading.Thread(target=maybe_push, kwargs={"min_interval": min_interval}, daemon=True, name="jarvis-sync-now").start()


def render_cloud_tab():
    st.markdown("#### ☁️ Cloud sync (free) - keeps your data safe on free hosting")
    st.caption("Free hosts wipe their files when they restart. Cloud sync saves `jarvis_data/` into a **private** GitHub repo and brings it back "
               "automatically. No need to ever open GitHub yourself.")
    ok, msg = check()
    (st.success if ok else st.info)(msg)
    stt = _state()
    if stt.get("last_push"):
        st.caption(f"Last upload: {time.strftime('%d %b %H:%M', time.localtime(stt['last_push']))} · {stt.get('size', 0) // 1024} KB")
    a, b = st.columns(2)
    if a.button("⬆️ Sync now", type="primary", use_container_width=True, disabled=not configured()):
        ok2, m2 = push()
        (st.success if ok2 else st.error)(m2)
    with b:
        if st.checkbox("I want to REPLACE local data with the cloud copy", key="cs_ok") and st.button("⬇️ Restore from cloud", use_container_width=True):
            ok2, m2 = pull()
            (st.success if ok2 else st.error)(m2 + (" Reload the page." if ok2 else ""))
    with st.expander("How to set it up (2 minutes)"):
        st.markdown("1. GitHub → **New repository** → name `jarvis-data` → **Private**.\n"
                    "2. GitHub → Settings → Developer settings → **Fine-grained tokens** → *Only select repositories* → that repo → permission **Contents: Read and write**.\n"
                    "3. Add to your `.env` (or the host's **Secrets**):\n```\nGITHUB_SYNC_TOKEN=github_pat_...\nGITHUB_SYNC_REPO=yourname/jarvis-data\n```\n"
                    "4. Press **Sync now**. From then on it uploads changes about every 5 minutes and restores on start-up.")
    with st.expander("🔑 Encryption key for hosted use"):
        st.caption("Chat titles/messages are encrypted. On a host that wipes files the key file would be lost too, so store a key as a secret instead.")
        if st.button("Generate a key"):
            try:
                from cryptography.fernet import Fernet
                st.code(f"JARVIS_ENCRYPTION_KEY={Fernet.generate_key().decode()}", language=None)
                st.warning("Copy it into Secrets NOW and keep a copy somewhere safe - without it old encrypted chats cannot be read.")
            except ImportError:
                st.error("pip install cryptography")
