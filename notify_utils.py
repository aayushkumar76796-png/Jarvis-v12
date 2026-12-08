"""Alerts WITHOUT SMTP.

1. Push notifications through ntfy (free, no account): pick a private topic, install the ntfy app (Android/iOS) or open
   https://ntfy.sh/<topic>, subscribe once - every Jarvis alert then pops up on your phone / tablet / PC.
2. "Just enter my email": ntfy can also forward each alert to your email address - no SMTP password, no Gmail setup.
   (The free ntfy.sh server limits emails per day; push has no such limit.)
3. SMTP stays available for people who prefer it.
Privacy: ntfy.sh is a public server - use the long random topic Jarvis generates and treat alerts as non-secret. You can
self-host ntfy and set NTFY_SERVER in .env.
"""
import base64
import os
import re
import secrets
import urllib.error
import urllib.request

import email_utils
from email_utils import send_reply_email

SERVER = os.environ.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
LAST_ERROR = ""


def new_topic(user):
    tail = secrets.token_urlsafe(8).lower().replace("_", "x").replace("-", "y")
    return f"jarvis-{re.sub(r'[^a-z0-9]', '', user.lower())[:10] or 'user'}-{tail}"


def valid_topic(t):
    return bool(t) and re.fullmatch(r"[A-Za-z0-9_-]{6,64}", t) is not None


def topic_url(topic):
    return f"{SERVER}/{topic}"


def _h(text):
    """RFC 2047 header encoding so emoji / non-latin text survive HTTP headers."""
    return "=?UTF-8?B?" + base64.b64encode(text.encode("utf-8")).decode() + "?="


def send_ntfy(topic, title, message, email="", priority=3, tags="bell"):
    global LAST_ERROR
    if not valid_topic(topic):
        LAST_ERROR = "Set a valid ntfy topic first."
        return False
    headers = {"Title": _h(title[:120]), "Priority": str(priority), "Tags": tags}
    if email and EMAIL_RE.match(email):
        headers["Email"] = email
    try:
        req = urllib.request.Request(topic_url(topic), data=message.encode("utf-8"), method="POST", headers=headers)
        with urllib.request.urlopen(req, timeout=8):
            LAST_ERROR = ""
            return True
    except urllib.error.HTTPError as e:
        LAST_ERROR = f"ntfy error HTTP {e.code}" + (" - daily email limit reached (push still works)" if e.code == 429 else "")
    except Exception as e:
        LAST_ERROR = f"Could not reach ntfy: {str(e)[:80]}"
    return False


def smtp_configured():
    return all(os.environ.get(k) for k in ("JARVIS_SMTP_HOST", "JARVIS_SMTP_USER", "JARVIS_SMTP_PASS"))


def deliver(s, user, to_email, subject, body):
    """Sends one alert through every channel the user switched on. Returns True if any channel worked."""
    sent = False
    if s.get("ntfy_enabled") and valid_topic(s.get("ntfy_topic", "")):
        email = to_email if (s.get("ntfy_email") and EMAIL_RE.match(to_email or "")) else ""
        sent = send_ntfy(s["ntfy_topic"], subject, body, email=email) or sent
    if s.get("email_alerts") and EMAIL_RE.match(to_email or ""):
        if smtp_configured() or not s.get("ntfy_enabled"):
            sent = send_reply_email(to_email, subject, body) or sent       # real SMTP, or saved to outbox when nothing is set up
    return sent
