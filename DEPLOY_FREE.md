# Put Jarvis on your phone - free, always reachable, no GitHub to open

Pick ONE path. Start with **A** (10 minutes). Use **B** if you want alerts 24/7.

| | A. Streamlit Community Cloud | B. Free always-on VM (Oracle / Google) | C. Termux (runs ON the phone) |
|---|---|---|---|
| Cost | free | free (card needed only to verify) | free |
| Effort | easiest | medium | fiddly / experimental |
| Always on | sleeps when unused | **24/7** | only while Termux runs |
| Study alerts when you're away | only while awake | **yes** | only while running |
| Mic / voice | yes (HTTPS) | yes (needs HTTPS - Tailscale) | yes (localhost) |
| Your data | kept by **Cloud sync** | disk (keeps) | phone storage |

Hosted Jarvis cannot control a PC / lights on your Wi-Fi (it is not on your network). Web actions, study tools, chat, voice, alerts all work.

---
## A. Streamlit Community Cloud (recommended start)
1. **Private GitHub repo**: create one (e.g. `jarvis-app`) and upload everything from the `jarvis` folder
   (`.env` and `jarvis_data/` are already excluded by `.gitignore` - never upload keys).
2. **Second private repo for your data**: `jarvis-data` (empty). Create a fine-grained token: GitHub → Settings → Developer settings →
   Fine-grained tokens → only `jarvis-data` → **Contents: Read and write**.
3. share.streamlit.io → *Create app* → pick `jarvis-app`, main file `Jarvis.py` → Advanced settings → Python 3.11 → **Secrets**, paste:
```
GROQ_API_KEY = "gsk_..."
JARVIS_ADMIN_PASSCODE = "choose-a-strong-passcode"
GITHUB_SYNC_TOKEN = "github_pat_..."
GITHUB_SYNC_REPO = "yourname/jarvis-data"
JARVIS_ENCRYPTION_KEY = "paste-from-My-Data-then-Cloud-sync-then-Generate-a-key"
ELEVENLABS_API_KEY = "..."          # optional
ELEVENLABS_VOICE_ID = "..."         # optional
```
   (Generate the encryption key once locally or in Codespaces: ☰ → My Data → Cloud sync → *Generate a key*.)
4. Deploy. You get a link like `https://yourname-jarvis.streamlit.app`.
5. **Install on the phone**: open that link in Chrome → ⋮ → **Add to Home screen** (or *Install app*). iPhone: Safari → Share → **Add to Home Screen**.
   You now open Jarvis from the icon - no GitHub involved.
6. First login: user **Aayush** + your `JARVIS_ADMIN_PASSCODE`. Then ☰ → My Data → Cloud sync → *Sync now*.

Good to know
- Free apps **sleep after a while without visitors**; open the link and tap *Wake up*. Alerts only run while it is awake.
- Files are wiped on restart - that is exactly what **Cloud sync** fixes (restores on start, uploads changes every ~5 min).
- The link is public: keep the strong passcode, and restrict viewers to your email in the app's *Share* settings if your plan allows.
- Streamlit shows apps inside a wrapper page, so the home-screen icon may open with the browser bar - it still works like an app.

---
## B. Free always-on VM (real backend, 24/7)
1. Create an **Always Free** VM: Oracle Cloud (Ampere A1 / AMD micro) or Google Cloud `e2-micro`. Ubuntu 22.04.
2. Upload the `jarvis` folder to the VM (e.g. `scp -r jarvis ubuntu@IP:~/jarvis`), fill `.env`.
3. `cd ~/jarvis && bash deploy/vm_setup.sh` - installs Python, packages, and a **systemd service** that restarts Jarvis forever.
4. HTTPS + private access with **Tailscale** (free): install Tailscale on the VM and on your phone (same account), enable HTTPS in the Tailscale admin console, then on the VM
   `sudo tailscale serve --bg 8501` (check Tailscale's docs if the command changed). Open `https://<vm-name>.<tailnet>.ts.net` on the phone → Add to Home screen.
   Do NOT open port 8501 to the internet.
5. Everything keeps its files on the VM disk; alerts/emails/ntfy run 24/7. Cloud sync is still a nice off-site backup.

---
## C. Termux on the phone (experimental)
Android only. Install **Termux from F-Droid** (not the Play Store), then:
```
pkg install -y git && cd ~ && (copy the jarvis folder here)
bash deploy/termux_setup.sh
streamlit run Jarvis.py
```
Open `http://localhost:8501` in Chrome → Add to Home screen. Some packages (pyarrow, pillow) can be slow or fail to install on Android - if so use path A.
Keep Termux alive with `termux-wake-lock`.

---
## Quick checklist
- [ ] `.env` / Secrets filled (GROQ_API_KEY at least)   - [ ] strong `JARVIS_ADMIN_PASSCODE`
- [ ] Cloud sync connected (green message in My Data → Cloud sync)   - [ ] Allow microphone + notifications for the site
- [ ] Control Panel → Alerts → push (ntfy) subscribed on the phone
