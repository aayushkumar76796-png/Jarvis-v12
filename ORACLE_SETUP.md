# Put Jarvis on a free Oracle Cloud server (always on, data kept on its disk, reachable from anywhere)

Free plans change - check Oracle's current Always Free terms when you sign up. **Keep your private GitHub data repo backup ON**: Oracle can
reclaim idle free servers, and the GitHub copy restores everything onto a new one.

## A. One-time, in your browser (about 20 minutes)
1. **Sign up**: oracle.com/cloud/free. A card is needed for identity check. Pick the home region carefully (it cannot be changed) - Mumbai or Hyderabad for India.
2. **Create the server**: Compute → Instances → Create instance.
   - Image: **Ubuntu 24.04** (Canonical). Shape: **Ampere A1 (VM.Standard.A1.Flex)**, 2 OCPU + 12 GB RAM (up to 4 OCPU / 24 GB is free).
     If it says *out of capacity*, try again later or another availability domain.
   - Networking: keep "Assign a public IPv4 address". Add/save an **SSH key** (download the private key file).
   - (Easiest) Under **Advanced options → Initialization script**, paste the whole `deploy/oracle_setup.sh` after filling the EDIT-ME values at its top. Then skip step 5.
3. **Open the web ports**: Networking → Virtual cloud networks → your VCN → Subnet → Security List → **Add Ingress Rules**:
   Source `0.0.0.0/0`, TCP, destination port **80**, and again for **443**.
4. **Free web name**: duckdns.org → sign in → create a name (e.g. `myjarvis`) → copy your **token**. Put `myjarvis.duckdns.org` as DOMAIN and the token as DUCKDNS_TOKEN.
   (HTTPS is required for the camera - face unlock - and the microphone.)

## B. Run the setup (skip if you used the initialization script)
5. Connect (Oracle "Cloud Shell" or an SSH app such as Termux): `ssh -i your_key ubuntu@<server public IP>`
   then: `curl -O <link to oracle_setup.sh>` or upload the file, and run **`sudo bash oracle_setup.sh`**. Answer the questions (Enter = skip).
   - **Keep the same `JARVIS_ENCRYPTION_KEY`** you used on Streamlit, and the same `GITHUB_SYNC_REPO` / token: Jarvis then pulls your whole backup
     automatically on first start (chats, syllabus, tasks, 3D library, memory, soul files).

## C. Check it
6. Open `https://myjarvis.duckdns.org` (first start may take a minute while Caddy gets its HTTPS certificate). Log in.
7. ☰ → Security → 🩺 **Is it saved?** and 🌐 **Internet check** should be green. Then reboot the server once and confirm everything is still there.
8. Everyday commands: `sudo journalctl -u jarvis -f` (live log) · `sudo jarvis-update` (pull new code from GitHub and restart) · `systemctl status jarvis`.

## Good to know
- Secrets live in `/opt/jarvis/.env` (never upload it to GitHub). The setup script never overwrites an existing backup with an empty one.
- Telegram: add `TELEGRAM_BOT_TOKEN` and `TELEGRAM_ALLOWED_USER` (see WHAT_CHANGED_AND_SETUP.md) - Jarvis then also answers on your phone and sends the 8 AM briefing.
- Not tested on a real Oracle server from here: if a step differs on your screen, send me the exact error line.
