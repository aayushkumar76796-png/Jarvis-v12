# Jarvis - what changed and how to set it up (everything is already wired into Jarvis.py)

## BEFORE YOU DEPLOY - upload EVERY file
Upload all the files in this zip's main folder (36 .py files + requirements.txt + the 3 small config files) to the SAME folder as Jarvis.py in GitHub.
GitHub web upload: repo -> Add file -> Upload files -> drag ALL files in -> Commit. Folders are NOT needed.
If something is missing, Jarvis now shows a red list of the missing file names instead of a cryptic error.
Replace your old requirements.txt with the new one (adds numpy + opencv for face unlock and 3D export). Streamlit must be 1.40 or newer.
realtime_ui.py, agent_utils.py, pages_utils.py are stand-ins I wrote (see STAND_IN_FILES.txt) - replace them with your originals if you have them.

## 🧠 Version 6 - what is new (ideas from the Jarvis-MT67 project, rebuilt for an online app)
Features of that project that need a physical Windows PC (mouse / keyboard control, Steam, local browser automation, microphone streaming) cannot run on a server - Jarvis keeps his PC Device Control for those when you run him on your own computer.
| Feature | How to use it |
|---|---|
| **Soul files** | ☰ → 🧬 Soul & Memory: `SOUL.md` + `identity.md` (owner edits - Jarvis's personality), `USER.md` (you write about yourself), `Learnings.md` (Jarvis adds lessons when you correct him), `Heartbeat.md` (written automatically at logout / lock: last session + continuity). All injected into every answer. Private per user. |
| **Long-term JSON memory** | Say `remember that my maths exam is on 12 Dec`, `forget my maths exam`, `what do you know about me`. Jarvis also quietly learns durable facts in the background. Edit in Soul & Memory → 🧠 Memory. File: `users/<You>/longterm.json`. |
| **Multi-step planner** | `/plan find ISRO news and the weather in Pune, then tell me what to wear` (or a long request with "…and then…"). Plans ≤ 6 steps, runs them, retries / swaps to a backup source on failure, saves every run (Soul & Memory → Tasks). |
| **Flight finder** | `find flights from Delhi to Tokyo next friday` → understands cities + date and opens the exact live Google Flights search (Jarvis cannot read live fares itself). |
| **Project builder** | `/build a to-do list website` → writes the files and gives you a zip to download. (Hosted Jarvis cannot run the code - run it on your computer.) |
| **Telegram** (optional) | Talk to Jarvis from your phone anywhere + an 8:00 IST morning briefing. Telegram → @BotFather → `/newbot` → token. Message your bot `/id` to see your number. Save `TELEGRAM_BOT_TOKEN` and `TELEGRAM_ALLOWED_USER` in Control Panel → API Keys. Only that one id is ever answered. Works while Jarvis is awake (always on Oracle). |
| **Face unlock repaired** | Security → Face unlock now has **🔧 Face diagnostics** (shows exactly what is missing, with a self-test button), a **basic camera** fallback (tick the box if the auto camera does not open), live enrolment progress, an adjustable match strictness (Relaxed / Normal / Strict) and clear error messages. **requirements.txt MUST contain `opencv-python-headless` and `numpy`** (the new one does) - then reboot. First use downloads two small model files. |
| **Owner side menu** | The owner sees **👑 Owner Vault** with a "N today" badge (what other users did today). Nobody else sees it. |
| **Oracle server setup** | `deploy/ORACLE_SETUP.md` + `deploy/oracle_setup.sh` (one command, always on, free HTTPS address). |

## 🌐 Version 5 - what was added before
| Feature | How to use it |
|---|---|
| **Jarvis is really online** (no more 2024 news) | Several news / search / weather sources with automatic backup, newest headlines first with their age ("25 min ago"), today's date in every answer, and a hard rule: if nothing could be fetched he says so instead of inventing old news. Owner: Security → 🌐 Internet check shows which sources work. **Add a free `TAVILY_API_KEY` (tavily.com) in Control Panel → API Keys - strongly recommended on Streamlit.** |
| **3D models from the Jarvis 3D Library** | Say `3d model of iron man`, `show me a 3d model of a ferrari most liked` (spelling mistakes are fine). Jarvis picks the most viewed (or most liked) real match, shows it in **Text Chat and the Orb**, gives the original-page link + author credit + licence, and saves it in your library (Gallery → 🧊 3D models → 🌐 3D Library). **Download** needs a free token saved as `MODEL3D_API_TOKEN` (Control Panel → API Keys): create it on the model site's account page under *Password & API* (it is the Sketchfab API token). Only models whose author allows downloads can be downloaded. Say `build a 3d model of X yourself` for the built-in AI builder. |
| **Professional side menu** | JARVIS header with online light, user card, **＋ New chat**, pages with glow-on-active + hover slide, **Recent chats list with time-ago and hover-delete**, Lock / Logout. Removed: "Jump to", Quick add, Clear screen. |
| **JSON package on the server too** | `jarvis_data/json_package/<User>/chat.<User>.json` etc. is refreshed in the background after every add / edit / delete (same files that go to your private GitHub vault). |

## 👑 OWNER-ONLY + JSON VAULT
**Owner = you** (the `Aayush` admin account, or set the Secret `JARVIS_OWNER = "YourUsername"`). Nobody else - not even another admin - can see other people's data.
| What | Who can see it |
|---|---|
| ☰ → **👑 Owner Vault**: every user's chats, files, activity feed, download-all | **Owner only** |
| My Data: shared files, full backup zip (it has everyone's data + key), restore, cloud sync | **Owner only** |
| Admin Dashboard: passwords, master memory, analytics, audit log | **Owner only** (other admins can only create users + answer requests, and cannot see / edit the owner) |
| API keys (add / change) | **Owner only** |
| Everyone's own chats, syllabus, tasks, notes | **That user only** (and the owner) |

**Why this matters:** before this fix, *any* logged-in user could open My Data, download a backup of everybody's data (with the encryption key), or upload a restore zip over the accounts file and make themselves admin.

**JSON vault - saved forever in your PRIVATE GitHub repo** (the same repo as GITHUB_SYNC_REPO), as readable files, one folder per user:
```
vault/Aayush/chat.Aayush.json       every chat + every message
vault/Aayush/voice.Aayush.json      Realtime Orb talks
vault/Aayush/syllabus.Aayush.json   + exams, study_plan, notes, flashcards, quizzes, study_log, tasks, reminders, memory, settings, profile, models3d, gallery
vault/Aayush/activity.Aayush.json   everything that user did
vault/_owner/users.index.json  activity.all.json  audit.all.json     (owner overview)
```
Every add / edit / delete is a new commit (about 20 s after the change), so GitHub History shows who changed what and when, forever.
Passwords, API keys and face data are NEVER put in the vault. The vault refuses to upload if the repo is public - **use a separate PRIVATE repo, never your public code repo.**
Activity recorded for every user: sign-in, sign-out, lock, pages opened, every message and action (image, 3D, email...), and "data saved" lines (syllabus, tasks...).

## New / upgraded
| Feature | Where |
|---|---|
| **Face unlock** - camera opens by itself, scans ~3 s, unlocks. No button. | Lock screen (after you set it up in ☰ → **Security → Face unlock**, 5 quick scans) |
| **Face sign-in** (optional, per person) | Security → Face unlock → switch on "Also sign in with my face". Passcode form always stays. |
| **Auto-lock** after N idle minutes | Security → Auto-lock (default off) |
| **API keys saved once** | Control Panel → API Keys now also saves them (encrypted + backed up). Security → API keys too. |
| **Nothing lost on add / edit / DELETE** | Cloud backup now notices deletions and uploads within ~20 s, in the background. Keeps a previous snapshot. Never overwrites the cloud with an empty server. |
| **"Is it saved?" check** | Security → 🩺 Is it saved? (green / red for encryption, key, cloud, waiting changes, Back up now) |
| **3D Studio** | Gallery → 3D models, or chat: `3d model of a castle`, `ultra detailed ...`, `edit 3d: make it red`, `solar system`, `dna`, `atom` |
| Phone app install | `static/` + `.streamlit/config.toml` (Add to Home screen) |

3D Studio: 17 shapes, animation, arrays, refine, 8 no-AI science presets (solar system, atom, DNA, arc reactor, water, Earth & Moon, rocket, gears),
viewer with orbit / pan / pinch, tap-a-part, parts list (hide / show), wireframe, exploded view, backgrounds, shadows, screenshot, fullscreen,
export .glb / .stl (3D print) / .obj / .json, import, download all.

## One-time setup on Streamlit (the ONLY things you ever type again)
Streamlit app → Settings → Secrets:
```
GITHUB_SYNC_TOKEN     = "github_pat_..."        # fine-grained token, Contents read+write, ONE private repo
GITHUB_SYNC_REPO      = "yourname/jarvis-data"  # a PRIVATE repo, separate from the code repo
JARVIS_ENCRYPTION_KEY = "..."                   # generate in My Data -> Cloud sync -> Generate a key. KEEP A COPY.
JARVIS_ADMIN_PASSCODE = "choose-a-strong-one"   # before first launch
```
Then add GROQ_API_KEY etc. in the app once (Control Panel -> API Keys). They survive every restart.

## Check it works
1. Security -> Is it saved? -> everything green, press **Back up right now**.
2. Streamlit -> Manage app -> **Reboot app**. Log in: chats, tasks, 3D models and API keys are all still there.

## Honest limits
- A webcam face match can be fooled by a photo of you. Keep a strong passcode; leave face sign-in off for admin accounts on a public link.
- Lose JARVIS_ENCRYPTION_KEY and old encrypted chats / saved keys cannot be read. Never upload .env or .jarvis_key (the .gitignore blocks them).
- Generated images and syllabus photos are not in the cloud backup unless you set JARVIS_SYNC_IMAGES=1.
- First face scan downloads two small model files (~38 MB) once. The camera and 3D viewer need HTTPS + internet (three.js from cdnjs).
