"""Save API keys ONCE - Jarvis remembers them after every restart/sleep.

  * Keys are encrypted (crypto_utils / JARVIS_ENCRYPTION_KEY) and written to jarvis_data/api_keys.enc.
  * Cloud sync (private GitHub repo) already backs up all of jarvis_data/, so the file comes back on a wiped host.
    Saving a key triggers an immediate upload - you never wait for the 5 minute timer.
  * load_into_environ() puts saved keys into os.environ, so the rest of Jarvis keeps using os.environ.get("GROQ_API_KEY").
  * A key saved here wins over a Streamlit Secret with the same name (so changing a key in the app really changes it).
    Remove it here to fall back to the Secret.

ONE-TIME bootstrap (these must stay in Streamlit Secrets because they are needed BEFORE any data can be restored):
    GITHUB_SYNC_TOKEN, GITHUB_SYNC_REPO, JARVIS_ENCRYPTION_KEY
"""
import json
import os
import re
import time

import streamlit as st

from data_paths import path as _dp

try:
    from crypto_utils import decrypt_text, encrypt_text, encryption_active
except Exception:
    encrypt_text = decrypt_text = None

    def encryption_active():
        return False

FILE = _dp("api_keys.enc")
NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{2,60}$")
# These three are needed BEFORE any saved data can be restored, so they can only live in Streamlit Secrets (or .env on your own PC).
BOOTSTRAP = {"GITHUB_SYNC_TOKEN", "GITHUB_SYNC_REPO", "JARVIS_ENCRYPTION_KEY"}
try:
    from env_utils import KNOWN_KEYS
    SUGGESTED = [k for k, _d in KNOWN_KEYS if k not in BOOTSTRAP]
except Exception:
    SUGGESTED = ["GROQ_API_KEY", "ELEVENLABS_API_KEY", "ELEVENLABS_VOICE_ID", "OPENAI_API_KEY", "CUSTOM_LLM_API_KEY", "JARVIS_ADMIN_PASSCODE"]


def _read():
    if not os.path.exists(FILE) or not decrypt_text:
        return {}
    try:
        return json.loads(decrypt_text(open(FILE, encoding="utf-8").read()))
    except Exception:
        return {}


def _write(d):
    if not encrypt_text or not encryption_active():
        raise RuntimeError("Encryption is not active (pip install cryptography) - refusing to store keys as plain text.")
    tmp = FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(encrypt_text(json.dumps(d)))
    os.replace(tmp, FILE)                                 # atomic: a crash can never leave a half-written file


def load_into_environ():
    """Call once at start-up (after cloud_sync.restore_if_empty()). Returns the names loaded."""
    keys = _read()
    for k, v in keys.items():
        if v:
            os.environ[k] = v
    return sorted(keys)


def names():
    return sorted(_read())


def save_key(name, value, sync=True):
    """-> (ok, message)"""
    name, value = (name or "").strip().upper(), (value or "").strip()
    if not NAME_RE.match(name):
        return False, "Name must be CAPITAL_LETTERS_AND_UNDERSCORES, e.g. GROQ_API_KEY."
    if name in BOOTSTRAP:
        return False, f"{name} must be set in Streamlit Secrets (it is needed before saved data can be restored)."
    if not value:
        return False, "Enter a value first."
    try:
        d = _read()
        d[name] = value
        _write(d)
    except Exception as e:
        return False, str(e)
    os.environ[name] = value
    return True, "Saved. " + (_push_now() if sync else "")


def delete_key(name, sync=True):
    d = _read()
    d.pop(name, None)
    _write(d)
    return "Removed. " + (_push_now() if sync else "")


def _push_now():
    try:
        import cloud_sync
        if not cloud_sync.configured():
            return "(Cloud sync is not set up, so this only survives while the server's disk does.)"
        ok, msg = cloud_sync.push()
        return "Backed up to your private repo ✅" if ok else f"Cloud backup failed: {msg}"
    except Exception as e:
        return f"Cloud backup failed: {str(e)[:80]}"


def _mask(v):
    return v[:4] + "••••••" + v[-4:] if len(v) > 10 else "••••••"


def render_api_key_manager(can_edit=True):
    """Control Panel block: add / replace / remove keys. Values are never shown in full."""
    st.markdown("#### 🔑 API keys (saved once, kept forever)")
    if not encrypt_text or not encryption_active():
        st.error("Encryption is not active (pip install cryptography) - keys cannot be saved safely.")
        return
    if not os.environ.get("JARVIS_ENCRYPTION_KEY"):
        st.warning("Add JARVIS_ENCRYPTION_KEY to your Streamlit Secrets first (My Data → Cloud sync → Generate a key). "
                   "Without it a host restart can make saved keys unreadable.")
    saved = _read()
    if saved:
        for k, v in saved.items():
            a, b = st.columns([5, 1])
            a.code(f"{k} = {_mask(v)}", language=None)
            if can_edit and b.button("🗑", key=f"ssdel_{k}", help=f"Remove {k}"):
                st.toast(delete_key(k))
                st.rerun()
    else:
        st.caption("Nothing saved yet - add your key below once.")
    if not can_edit:
        return
    with st.form("ss_form", clear_on_submit=True):
        pick = st.selectbox("Which key", SUGGESTED + ["Other…"])
        other = st.text_input("Custom name", placeholder="MY_SERVICE_API_KEY") if pick == "Other…" else ""
        val = st.text_input("Value", type="password")
        if st.form_submit_button("💾 Save key", type="primary"):
            ok, msg = save_key(other if pick == "Other…" else pick, val)
            if ok:
                st.toast(msg)
                st.rerun()
            st.error(msg)
