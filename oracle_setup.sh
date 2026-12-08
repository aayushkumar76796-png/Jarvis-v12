#!/usr/bin/env bash
# =====================================================================================================================
#  JARVIS one-command setup for a free Oracle Cloud VM (Ubuntu 22.04 / 24.04, ARM or AMD)  -  also works on any Ubuntu server.
#  Installs Python + Jarvis, keeps it running forever (systemd), gives it a free HTTPS address (Caddy + DuckDNS), restores your data.
#
#  Easiest: paste this whole file into  Create instance -> Advanced options -> Initialization script  (cloud-init), after filling the
#  EDIT-ME values below.  Or SSH in and run:   sudo bash oracle_setup.sh      (it will ask for anything you left empty)
# =====================================================================================================================
set -euo pipefail

# ---------------- EDIT ME (or leave empty and answer the questions) ----------------
CODE_REPO="${CODE_REPO:-}"                       # your GitHub code repo, e.g. https://github.com/yourname/jarvis-.git
CODE_TOKEN="${CODE_TOKEN:-}"                     # GitHub token - ONLY if that code repo is private
DOMAIN="${DOMAIN:-}"                             # e.g. myjarvis.duckdns.org   (make it free at duckdns.org)
DUCKDNS_TOKEN="${DUCKDNS_TOKEN:-}"               # your DuckDNS token (keeps the name pointing at this VM)
GITHUB_SYNC_REPO="${GITHUB_SYNC_REPO:-}"         # your PRIVATE data repo, e.g. yourname/jarvis-data
GITHUB_SYNC_TOKEN="${GITHUB_SYNC_TOKEN:-}"       # fine-grained token: Contents read+write on that ONE repo
JARVIS_ENCRYPTION_KEY="${JARVIS_ENCRYPTION_KEY:-}"  # the SAME key you used on Streamlit (needed to read old chats). Empty = make a new one (fresh start only)
JARVIS_ADMIN_PASSCODE="${JARVIS_ADMIN_PASSCODE:-}"
GROQ_API_KEY="${GROQ_API_KEY:-}"; TAVILY_API_KEY="${TAVILY_API_KEY:-}"; MODEL3D_API_TOKEN="${MODEL3D_API_TOKEN:-}"
TELEGRAM_BOT_TOKEN="${TELEGRAM_BOT_TOKEN:-}"; TELEGRAM_ALLOWED_USER="${TELEGRAM_ALLOWED_USER:-}"
# ------------------------------------------------------------------------------------
APP_DIR="${APP_DIR:-/opt/jarvis}"; APP_USER="${APP_USER:-ubuntu}"; PORT=8501
ROOT="${ROOT:-}"                                 # only used by the test mode (JARVIS_RENDER_ONLY=1)
LOG() { echo -e "\n\033[1;33m▶ $*\033[0m"; }

ask() { # ask VAR "question"  - only when a person is typing
  local var="$1" q="$2" val=""
  if [ -z "${!var:-}" ] && [ -t 0 ]; then read -r -p "$q (Enter = skip): " val || true; printf -v "$var" '%s' "$val"; fi
}

render_env() {
  mkdir -p "$ROOT$APP_DIR"; local f="$ROOT$APP_DIR/.env"; : > "$f"
  for v in GITHUB_SYNC_REPO GITHUB_SYNC_TOKEN JARVIS_ENCRYPTION_KEY JARVIS_ADMIN_PASSCODE GROQ_API_KEY TAVILY_API_KEY MODEL3D_API_TOKEN TELEGRAM_BOT_TOKEN TELEGRAM_ALLOWED_USER; do
    if [ -n "${!v:-}" ]; then val="${!v//\\/\\\\}"; val="${val//\"/\\\"}"; printf '%s="%s"\n' "$v" "$val" >> "$f"; fi
  done
  echo 'JARVIS_LOCAL="0"' >> "$f"; chmod 600 "$f"
}

render_service() {
  mkdir -p "$ROOT/etc/systemd/system"
  cat > "$ROOT/etc/systemd/system/jarvis.service" << EOF
[Unit]
Description=Jarvis AI assistant
After=network-online.target
Wants=network-online.target

[Service]
User=$APP_USER
WorkingDirectory=$APP_DIR
EnvironmentFile=$APP_DIR/.env
ExecStart=$APP_DIR/venv/bin/streamlit run Jarvis.py --server.port $PORT --server.address 127.0.0.1 --server.headless true --browser.gatherUsageStats false --server.enableStaticServing true
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
}

render_caddy() {
  mkdir -p "$ROOT/etc/caddy"
  if [ -n "$DOMAIN" ]; then
    printf '%s {\n    encode gzip\n    reverse_proxy 127.0.0.1:%s\n}\n' "$DOMAIN" "$PORT" > "$ROOT/etc/caddy/Caddyfile"
  else
    printf ':80 {\n    reverse_proxy 127.0.0.1:%s\n}\n' "$PORT" > "$ROOT/etc/caddy/Caddyfile"
  fi
}

safety_check() {
  if [ -n "$GITHUB_SYNC_REPO" ] && [ -z "$JARVIS_ENCRYPTION_KEY" ]; then
    echo "STOP: you set GITHUB_SYNC_REPO (an existing backup) but no JARVIS_ENCRYPTION_KEY."
    echo "A new key could NOT read your old chats. Paste the SAME key you used on Streamlit (Streamlit -> Settings -> Secrets), then run again."
    exit 1
  fi
}

if [ "${JARVIS_RENDER_ONLY:-0}" = "1" ]; then safety_check; render_env; render_service; render_caddy; echo "rendered into $ROOT"; exit 0; fi

# ---------------- real install ----------------
[ "$(id -u)" = 0 ] || exec sudo -E bash "$0" "$@"
for q in "CODE_REPO|Your GitHub code repo URL" "DOMAIN|Your DuckDNS name (e.g. myjarvis.duckdns.org)" "DUCKDNS_TOKEN|DuckDNS token" "GITHUB_SYNC_REPO|Private data repo (yourname/jarvis-data)" \
         "GITHUB_SYNC_TOKEN|GitHub token for that data repo" "JARVIS_ENCRYPTION_KEY|Your encryption key (same as on Streamlit)" "JARVIS_ADMIN_PASSCODE|Admin passcode" "GROQ_API_KEY|Groq API key" "TAVILY_API_KEY|Tavily key (free, for live news)"; do
  ask "${q%%|*}" "${q#*|}"
done
safety_check

LOG "1/7  Installing system packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y python3 python3-venv python3-pip git curl ca-certificates gnupg iptables
id "$APP_USER" >/dev/null 2>&1 || useradd -m -s /bin/bash "$APP_USER"
mkdir -p "$APP_DIR"; chown "$APP_USER":"$APP_USER" "$APP_DIR"

LOG "2/7  Getting the Jarvis code"
if [ -n "$CODE_REPO" ]; then
  URL="$CODE_REPO"; [ -n "$CODE_TOKEN" ] && URL="${CODE_REPO/https:\/\//https://x-access-token:$CODE_TOKEN@}"
  if [ -d "$APP_DIR/.git" ]; then sudo -u "$APP_USER" git -C "$APP_DIR" pull --ff-only; else sudo -u "$APP_USER" git clone --depth 1 "$URL" "$APP_DIR.tmp" && cp -a "$APP_DIR.tmp/." "$APP_DIR/" && rm -rf "$APP_DIR.tmp"; fi
fi
[ -f "$APP_DIR/Jarvis.py" ] || { echo "Jarvis.py not found in $APP_DIR. Set CODE_REPO, or upload your files to $APP_DIR and run again."; exit 1; }
chown -R "$APP_USER":"$APP_USER" "$APP_DIR"

LOG "3/7  Python environment (this takes a few minutes)"
sudo -u "$APP_USER" python3 -m venv "$APP_DIR/venv"
sudo -u "$APP_USER" "$APP_DIR/venv/bin/pip" install --upgrade pip wheel >/dev/null
sudo -u "$APP_USER" "$APP_DIR/venv/bin/pip" install -r "$APP_DIR/requirements.txt" || {
  echo "A package failed - retrying without face-unlock extras"; grep -viE "opencv|numpy" "$APP_DIR/requirements.txt" > /tmp/req_min.txt
  sudo -u "$APP_USER" "$APP_DIR/venv/bin/pip" install -r /tmp/req_min.txt; }
if [ -z "$JARVIS_ENCRYPTION_KEY" ]; then
  JARVIS_ENCRYPTION_KEY="$("$APP_DIR/venv/bin/python" -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"
  echo -e "\n\033[1;31m  NEW ENCRYPTION KEY (write it down - without it saved chats / keys can never be read again):\n  $JARVIS_ENCRYPTION_KEY\033[0m"
fi

LOG "4/7  Settings + auto-start service"
render_env; chown "$APP_USER":"$APP_USER" "$APP_DIR/.env"; render_service
cat > /usr/local/bin/jarvis-update << EOF
#!/usr/bin/env bash
set -e
sudo -u $APP_USER git -C $APP_DIR pull --ff-only
sudo -u $APP_USER $APP_DIR/venv/bin/pip install -r $APP_DIR/requirements.txt
systemctl restart jarvis && echo "Jarvis updated."
EOF
chmod +x /usr/local/bin/jarvis-update

LOG "5/7  HTTPS web address (Caddy)"
if ! command -v caddy >/dev/null 2>&1; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg || true
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' -o /etc/apt/sources.list.d/caddy-stable.list || true
  apt-get update -y || true; apt-get install -y caddy || apt-get install -y caddy
fi
render_caddy
if [ -n "$DOMAIN" ] && [ -n "$DUCKDNS_TOKEN" ]; then
  SUB="${DOMAIN%.duckdns.org}"
  echo "*/5 * * * * root curl -fsS \"https://www.duckdns.org/update?domains=$SUB&token=$DUCKDNS_TOKEN&ip=\" >/var/log/duckdns.log 2>&1" > /etc/cron.d/duckdns
  curl -fsS "https://www.duckdns.org/update?domains=$SUB&token=$DUCKDNS_TOKEN&ip=" || true
fi

LOG "6/7  Opening web ports 80 and 443 inside the VM"
for p in 80 443; do iptables -C INPUT -p tcp --dport $p -j ACCEPT 2>/dev/null || iptables -I INPUT 1 -p tcp --dport $p -j ACCEPT; done
(netfilter-persistent save 2>/dev/null || { mkdir -p /etc/iptables; iptables-save > /etc/iptables/rules.v4; }) || true

LOG "7/7  Starting Jarvis"
systemctl daemon-reload; systemctl enable --now jarvis; systemctl enable caddy; systemctl restart caddy
sleep 4
echo -e "\n\033[1;32m✅ Jarvis is running.\033[0m"
echo "   Address : ${DOMAIN:+https://$DOMAIN}${DOMAIN:-http://<your VM public IP>  (camera + microphone need HTTPS - add a DuckDNS name)}"
echo "   Logs    : sudo journalctl -u jarvis -f          Update: sudo jarvis-update          Status: systemctl status jarvis"
echo "   Reminder: ALSO open ports 80 and 443 in the Oracle console (Networking -> VCN -> Security List -> Ingress Rules)."
