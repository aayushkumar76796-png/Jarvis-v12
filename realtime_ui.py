"""Realtime Orb screen + quick command chips.   (Stand-in written to match Jarvis.py's calls - replace with your original if you find it.)

render_orb(slot, display_name, state, hud)  -> draws the glowing orb + HUD chips into an st.empty() slot (call again to animate a new state)
render_command_chips(can, local)            -> row of one-tap commands; returns the chip key that was pressed (or None)
"""
import streamlit as st

ORB_COLORS = {"Gold": ("#ff9a1f", "255,154,31"), "Cyan": ("#00e5ff", "0,229,255"), "Violet": ("#b388ff", "179,136,255"),
              "Green": ("#3ddc84", "61,220,132"), "Red": ("#ff5252", "255,82,82"), "White": ("#e8f4ff", "232,244,255")}
STATES = {"idle": ("ONLINE", "Say “hey Jarvis” or type below.", 4.0), "listening": ("LISTENING", "I’m listening…", 1.6),
          "thinking": ("THINKING", "Working it out…", 1.1), "responding": ("ANSWERING", "Here is what I found…", 0.9), "reading": ("READING", "Reading your file…", 1.4),
          "searching": ("SEARCHING", "Checking live sources…", 1.0), "imaging": ("CREATING", "Building it for you…", 1.0),
          "speaking": ("SPEAKING", "Answering out loud…", 0.7), "error": ("ERROR", "Something went wrong.", 6.0)}


def render_orb(slot, display_name, state="idle", hud=None):
    s = st.session_state.get("settings", {})
    hexc, rgb = ORB_COLORS.get(s.get("orb_color", "Gold"), ORB_COLORS["Gold"])
    label, sub, speed = STATES.get(state, STATES["idle"])
    chips = "".join(f'<span class="rt-chip"><small>{k}</small><b>{v}</b></span>' for k, v in (hud or {}).items())
    waves = '<i class="rt-wave"></i><i class="rt-wave w2"></i>' if state in ("speaking", "listening") else ""
    slot.markdown(f"""
<style>
.rt-wrap{{display:flex;flex-direction:column;align-items:center;gap:.7rem;padding:.6rem 0 .2rem}}
.rt-orb{{position:relative;width:150px;height:150px;border-radius:50%;
  background:radial-gradient(circle at 35% 30%,#fff 0,{hexc} 22%,rgba({rgb},.55) 52%,rgba({rgb},.08) 72%,transparent 74%);
  box-shadow:0 0 38px rgba({rgb},.65),0 0 90px rgba({rgb},.3);animation:rt-pulse {speed}s ease-in-out infinite}}
.rt-orb:before{{content:"";position:absolute;inset:-12px;border-radius:50%;border:2px dashed rgba({rgb},.55);animation:rt-spin {speed * 6}s linear infinite}}
.rt-wave{{position:absolute;inset:0;border-radius:50%;border:2px solid rgba({rgb},.6);animation:rt-ring {speed * 1.6}s ease-out infinite}}
.rt-wave.w2{{animation-delay:{speed * .8}s}}
@keyframes rt-pulse{{0%,100%{{transform:scale(1)}}50%{{transform:scale(1.07)}}}}
@keyframes rt-spin{{to{{transform:rotate(360deg)}}}}
@keyframes rt-ring{{from{{transform:scale(1);opacity:.8}}to{{transform:scale(1.9);opacity:0}}}}
.rt-title{{font-family:'Chakra Petch',sans-serif;letter-spacing:.3em;color:{hexc};font-weight:700}}
.rt-sub{{color:var(--j-muted,#9aa);font-size:.85rem}}
.rt-hud{{display:flex;flex-wrap:wrap;gap:.4rem;justify-content:center;max-width:760px}}
.rt-chip{{border:1px solid rgba({rgb},.35);background:rgba({rgb},.07);border-radius:10px;padding:.2rem .6rem;text-align:center;min-width:84px}}
.rt-chip small{{display:block;font-size:.6rem;letter-spacing:.14em;color:var(--j-muted,#9aa);text-transform:uppercase}}
.rt-chip b{{font-weight:500;font-size:.82rem}}
@media (prefers-reduced-motion:reduce){{.rt-orb,.rt-orb:before,.rt-wave{{animation:none}}}}
</style>
<div class="rt-wrap"><div class="rt-orb">{waves}</div>
<div class="rt-title">JARVIS · {label}</div><div class="rt-sub">{display_name}, {sub}</div><div class="rt-hud">{chips}</div></div>""", unsafe_allow_html=True)


_CHIPS = [("image", "🖼️ Image", "image"), ("model3d", "🧊 3D model", "image"), ("email", "✉️ Email", "email"), ("clipboard", "📋 Clipboard", "chat"),
          ("schedule", "🕒 Schedule", "tasks"), ("news", "📰 News", "web"), ("brief", "🗞️ Brief", "study"), ("quiz", "🧠 Quiz me", "study"),
          ("next", "📚 Study next", "study"), ("screen", "🖥️ My screen", "vision")]


def render_command_chips(can, local=False):
    """One-tap commands. Returns the key of the pressed chip, else None."""
    shown = [c for c in _CHIPS if can(c[2]) and (c[0] != "screen" or local)]
    pressed = None
    for row in range(0, len(shown), 5):
        part = shown[row:row + 5]
        for col, (key, label, _perm) in zip(st.columns(len(part)), part):
            if col.button(label, key=f"chip_{key}", use_container_width=True):
                pressed = key
    return pressed
