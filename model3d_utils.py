"""Jarvis 3D Studio - 'generate a 3D model of Iron Man Mark 85'.

Jarvis designs the object from whitelisted 3-D building blocks (a JSON scene - no generated code ever runs).
Upgrades over the first version (old saved models still open):
  * 17 shapes: box, sphere, hemisphere, cylinder, cone, pyramid, prism, capsule, torus, ring, plane, 3 solids,
    plus lathe (vases, wheels, bodies), tube (pipes, tails) and extrude (gears, wings, logos) from point lists.
  * per-part material (colour, metal, roughness, opacity, glow), radial arrays (spokes, blades, bolts), mirror,
    and animation (spin, orbit, bob, pulse, swing) - e.g. a working solar system or spinning turbine.
  * Detail levels (Simple / Detailed / Ultra) and "Refine": tell Jarvis "make the wings bigger, paint it red".
  * 5 built-in science presets that need no AI (solar system, atom, DNA, arc reactor, water molecule).
  * Pro viewer: orbit / pan / pinch, click a part to see its name, wireframe, exploded view, 4 backgrounds,
    soft shadows, glow halos, pause, screenshot (PNG), fullscreen, reset.
  * Export for real use: .glb (Blender, AR, web), .stl (3D printing), .obj + .mtl, .json (Jarvis scene).
Same public functions as before: validate_scene, generate_scene, save_scene, load_scene, list_scenes, delete_scene,
render_viewer, render_models_page (now render_models_page(user, client=None, model=None)).
"""
import io
import json
import math
import os
import re
import struct
import uuid
import zipfile
from datetime import datetime

import streamlit as st
import streamlit.components.v1 as components

from data_paths import path as _dp
from html_safe import js

ROOT = _dp("models3d")

# shape -> how many numbers in "size"
SHAPES = {"box": 3, "sphere": 1, "hemisphere": 1, "cylinder": 3, "cone": 2, "pyramid": 2, "prism": 3, "capsule": 2,
          "torus": 2, "ring": 3, "plane": 2, "icosahedron": 1, "octahedron": 1, "tetrahedron": 1,
          "lathe": 0, "tube": 1, "extrude": 1}
POINT_DIM = {"lathe": 2, "tube": 3, "extrude": 2}
POINT_MIN = {"lathe": 2, "tube": 2, "extrude": 3}
BGS = ("dark", "studio", "space", "sunset")
GROUNDS = ("grid", "floor", "none")
ANIMS = ("spin", "orbit", "bob", "pulse", "swing")
DETAIL = {"Simple": (25, 45, 7000), "Detailed": (50, 100, 8000), "Ultra": (100, 160, 9000)}
MAX_PARTS, MAX_INSTANCES = 200, 2500

_PROMPT = """You are an expert 3D modeller. Build the requested object from primitives and reply with ONLY one JSON object (no prose, no markdown):
{"title":"short name","environment":{"bg":"dark|studio|space|sunset","ground":"grid|floor|none","autorotate":true},
"parts":[{"name":"left wing","shape":"...","size":[...],"pos":[x,y,z],"rot":[rx,ry,rz],"color":"#rrggbb","metal":0.0-1.0,"rough":0.0-1.0,"opacity":0.05-1,"glow":false,"mirror":false,
"array":{"count":2-48,"axis":"y"},"anim":{"type":"spin|orbit|bob|pulse|swing","axis":"y","speed":1,"amp":1},"points":[...]}]}
Shapes and size: box [w,h,d]; sphere [r]; hemisphere [r]; cylinder [rTop,rBottom,h]; cone [r,h]; pyramid [r,h]; prism [r,h,sides 3-12]; capsule [r,bodyLength];
torus [R,tube]; ring [inner,outer,thickness] (flat, lies in the XZ plane); plane [w,h]; icosahedron|octahedron|tetrahedron [r];
lathe (size []) with points [[radius,y],...] bottom to top = a surface of revolution (vases, bottles, wheels, bodies, domes, rocket noses);
tube [radius] with points [[x,y,z],...] = a pipe along a path of 2-12 points (tails, cables, tentacles, handles);
extrude [depth] with points [[x,y],...] = a polygon outline of 3-16 points pushed into 3D (gears, wings, shields, logos).
Rules: the object is about 4 units tall, centred at the origin, y is up, z faces the viewer. rot is in DEGREES. Give EVERY part a short unique "name".
"mirror": true duplicates the part on the other side (x -> -x) - use it for arms, legs, wings, wheels, eyes.
"array": repeats the part rotated around the model's axis (wheel spokes, turbine blades, petals, bolts); pos is the offset of the first copy.
glow=true for lights / reactors / eyes. Add "anim" ONLY where motion is natural (wheels spin, planets orbit, rotors spin, lights pulse).
Use real detail (trim, panels, lights, joints) and realistic colours. Omit fields you do not need."""


# ----------------------------------------------------------------- validation
def _num(v, d=0.0, lo=-20, hi=20):
    try:
        x = float(v)
        return d if x != x else max(lo, min(hi, x))
    except Exception:
        return d


def _vec(v, n, lo=-20, hi=20, fill=0.0):
    out = []
    for x in list(v or [])[:n]:
        out.append(_num(x, fill, lo, hi))
    return out + [fill] * (n - len(out))


def _points(raw, dim):
    pts = []
    for q in list(raw or [])[:96]:
        try:
            pts.append([_num(c, 0, -12, 12) for c in list(q)[:dim]] + [0.0] * (dim - len(list(q)[:dim])))
        except Exception:
            continue
    return pts


def _clean(s, n=40):
    return re.sub(r"[<>&\"'`\\]", "", str(s or "")).strip()[:n]


def validate_scene(raw):
    """Clamps everything the model returned - only whitelisted shapes, numbers and colours get through."""
    parts, instances = [], 0
    for p in (raw.get("parts") or [])[:MAX_PARTS]:
        if not isinstance(p, dict) or p.get("shape") not in SHAPES:
            continue
        shape = p["shape"]
        size = [_num(x, 1, 0.01, 12) for x in (p.get("size") or [])][:SHAPES[shape]]
        size += [1.0] * (SHAPES[shape] - len(size))
        if shape == "prism":
            size[2] = float(max(3, min(12, round(size[2]))))
        if shape == "ring" and size[1] <= size[0]:
            size[1] = size[0] + 0.1
        pts = []
        if shape in POINT_DIM:
            pts = _points(p.get("points"), POINT_DIM[shape])
            if len(pts) < POINT_MIN[shape]:
                continue
            if shape == "lathe":
                pts = [[abs(a), b] for a, b in pts]
        col = p.get("color") if re.fullmatch(r"#[0-9a-fA-F]{6}", str(p.get("color", ""))) else "#9aa7c7"
        metal = _num(p.get("metal", .3), .3, 0, 1)
        part = {"name": _clean(p.get("name")) or shape, "shape": shape, "size": size,
                "pos": _vec(p.get("pos"), 3), "rot": _vec(p.get("rot"), 3, -360, 360),
                "color": col, "metal": metal, "glow": bool(p.get("glow")), "mirror": bool(p.get("mirror"))}
        if p.get("rough") is not None:
            part["rough"] = _num(p.get("rough"), .5, 0, 1)
        if p.get("opacity") is not None and _num(p.get("opacity"), 1, 0.05, 1) < 1:
            part["opacity"] = _num(p.get("opacity"), 1, 0.05, 1)
        if pts:
            part["points"] = pts
        arr = p.get("array")
        if isinstance(arr, dict):
            cnt = int(_num(arr.get("count"), 0, 0, 48))
            if cnt >= 2:
                part["array"] = {"count": cnt, "axis": arr.get("axis") if arr.get("axis") in ("x", "y", "z") else "y"}
        an = p.get("anim")
        if isinstance(an, dict) and an.get("type") in ANIMS:
            part["anim"] = {"type": an["type"], "axis": an.get("axis") if an.get("axis") in ("x", "y", "z") else "y",
                            "speed": _num(an.get("speed"), 1, -6, 6), "amp": _num(an.get("amp"), 1, 0, 3)}
        n_inst = (part.get("array", {}).get("count", 1)) * (2 if part["mirror"] and abs(part["pos"][0]) > .001 else 1)
        if instances + n_inst > MAX_INSTANCES:
            continue
        instances += n_inst
        parts.append(part)
    if not parts:
        raise ValueError("the model returned no usable parts")
    env = raw.get("environment") if isinstance(raw.get("environment"), dict) else {}
    return {"v": 2, "title": _clean(raw.get("title"), 60) or "3D model",
            "environment": {"bg": env.get("bg") if env.get("bg") in BGS else "dark",
                            "ground": env.get("ground") if env.get("ground") in GROUNDS else "grid",
                            "autorotate": env.get("autorotate") is not False},
            "parts": parts}


def scene_stats(scene):
    inst = sum((p.get("array", {}).get("count", 1)) * (2 if p.get("mirror") and abs(p["pos"][0]) > .001 else 1)
               for p in scene["parts"])
    return len(scene["parts"]), inst


def _salvage_parts(txt):
    """Reads every COMPLETE part object out of truncated / messy JSON (brace + string aware)."""
    i = txt.find('"parts"')
    j = txt.find("[", i) if i >= 0 else -1
    if j < 0:
        return []
    out, depth, start, in_str, esc = [], 0, None, False, False
    for k in range(j + 1, len(txt)):
        c = txt[k]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
            continue
        if c == '"':
            in_str = True
        elif c == "{":
            if depth == 0:
                start = k
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0 and start is not None:
                chunk = txt[start:k + 1]
                for cand in (chunk, re.sub(r",\s*([}\]])", r"\1", chunk)):
                    try:
                        out.append(json.loads(cand))
                        break
                    except Exception:
                        continue
                start = None
        elif c == "]" and depth == 0:
            break
    return out


def _extract(txt):
    """Gets a scene out of messy model output: clean JSON, fenced JSON, JSON with chatter, or TRUNCATED JSON."""
    txt = re.sub(r"```(?:json)?", "", txt or "")
    m = re.search(r"\{.*\}", txt, re.S)
    if m:
        for cand in (m.group(0), re.sub(r",\s*([}\]])", r"\1", m.group(0))):
            try:
                d = json.loads(cand)
                if isinstance(d, dict) and d.get("parts"):
                    return d
            except Exception:
                pass
    parts = _salvage_parts(txt)
    if parts:
        t = re.search(r'"title"\s*:\s*"([^"]{1,60})"', txt)
        return {"title": t.group(1) if t else "3D model", "parts": parts}
    return None


def _ask(client, model, system, user, tokens, tries=3):
    last = "the AI did not answer"
    for attempt in range(tries):
        extra = "" if attempt == 0 else "\nIMPORTANT: output ONLY the JSON object - no explanation, no markdown. Use fewer parts."
        kwargs = {"model": model, "temperature": 0.4 if attempt == 0 else 0.2,
                  "messages": [{"role": "system", "content": system + extra}, {"role": "user", "content": user}]}
        if attempt == 0:
            kwargs.update(response_format={"type": "json_object"}, max_tokens=tokens)
        else:
            kwargs.update(max_tokens=tokens)
        try:
            r = client.chat.completions.create(**kwargs)
        except Exception as e:                       # e.g. this endpoint has no JSON mode - try the next style
            last = str(e)[:120]
            continue
        msg = r.choices[0].message
        raw = (msg.content or "") or (getattr(msg, "reasoning", "") or "") or (getattr(msg, "reasoning_content", "") or "")
        data = _extract(raw)
        if data:
            try:
                return validate_scene(data)
            except Exception as e:
                last = str(e)
        else:
            last = "the reply had no shapes"
    raise ValueError(f"I couldn't design that model ({last}). Try again, or describe it a bit more simply - e.g. 'Iron Man robot'.")


def generate_scene(client, model, prompt, detail="Detailed"):
    lo, hi, tokens = DETAIL.get(detail, DETAIL["Detailed"])
    return _ask(client, model, _PROMPT + f"\nUse {lo}-{hi} parts.", f"Build: {prompt}", tokens)


def refine_scene(client, model, scene, instruction):
    """Edits an existing model by instruction ('make the wings bigger and paint it red'). Returns a new scene."""
    compact = json.dumps(scene, separators=(",", ":"))[:24000]
    sys_ = _PROMPT + "\nYou are EDITING an existing scene. Apply the user's change and return the COMPLETE updated scene in the same format. Keep everything else as it is."
    return _ask(client, model, sys_, f"Current scene:\n{compact}\n\nChange: {instruction}", 9000)


# ----------------------------------------------------------------- presets (no AI needed)
def _P(shape, size, pos=(0, 0, 0), color="#9aa7c7", **kw):
    d = {"shape": shape, "size": list(size), "pos": list(pos), "color": color}
    d.update(kw)
    return d


def preset_solar_system():
    parts = [_P("sphere", [1.2], color="#ffcc33", glow=True, name="Sun", anim={"type": "spin", "axis": "y", "speed": .2})]
    data = [("Mercury", .12, 1.9, "#b0a090"), ("Venus", .2, 2.5, "#e8c07a"), ("Earth", .22, 3.1, "#3b82f6"), ("Mars", .17, 3.7, "#e2573b"),
            ("Jupiter", .6, 4.9, "#d9a066"), ("Saturn", .5, 6.2, "#e6d29a"), ("Uranus", .32, 7.3, "#7fe0e6"), ("Neptune", .3, 8.2, "#4b6cf0")]
    for name, r, d, col in data:
        sp = round(2.4 / d ** 1.5, 3)
        parts.append(_P("torus", [d, .008], color="#8890a0", opacity=.35, rot=[90, 0, 0], name=name + " orbit"))
        orb = {"type": "orbit", "axis": "y", "speed": sp}
        parts.append(_P("sphere", [r], (d, 0, 0), col, name=name, metal=.1, anim=orb))
        if name == "Saturn":
            parts.append(_P("ring", [r * 1.4, r * 2.1, .02], (d, 0, 0), "#d8c9a0", rot=[18, 0, 12], name="Saturn ring", anim=orb))
    return validate_scene({"title": "Solar system", "environment": {"bg": "space", "ground": "none"}, "parts": parts})


def preset_atom():
    parts, g = [], math.pi * (3 - math.sqrt(5))
    for i in range(12):                                   # nucleus: 6 protons + 6 neutrons on a golden spiral
        y = 1 - 2 * (i + .5) / 12
        r = math.sqrt(1 - y * y)
        parts.append(_P("sphere", [.17], (.26 * r * math.cos(g * i), .26 * y, .26 * r * math.sin(g * i)),
                        "#e53935" if i % 2 == 0 else "#90a4ae", name="Proton" if i % 2 == 0 else "Neutron", metal=.2,
                        anim={"type": "pulse", "speed": 3, "amp": .4}))
    for k, (rad, n, sp) in enumerate([(1.3, 2, 1.6), (2.1, 4, 1.0)]):
        parts.append(_P("torus", [rad, .012], color="#80deea", opacity=.5, rot=[90, 0, 0], name=f"Shell {k + 1}"))
        parts.append(_P("sphere", [.09], (rad, 0, 0), "#00e5ff", glow=True, name=f"Electron (shell {k + 1})",
                        array={"count": n, "axis": "y"}, anim={"type": "orbit", "axis": "y", "speed": sp}))
    return validate_scene({"title": "Carbon atom (Bohr model)", "environment": {"bg": "space", "ground": "none"}, "parts": parts})


def preset_dna():
    parts, R = [], .9
    for i in range(22):
        y, th = -2.1 + i * .2, i * .55
        ex, ez = math.cos(th) * R, -math.sin(th) * R
        a_col, b_col = [("#ff9800", "#2196f3"), ("#4caf50", "#e53935")][i % 2]
        orb = {"type": "orbit", "axis": "y", "speed": .6}
        for sgn, col in ((1, a_col), (-1, b_col)):
            parts.append(_P("cylinder", [.05, .05, R], (sgn * ex / 2, y, sgn * ez / 2), col, rot=[0, math.degrees(th), 90], name="Base pair", anim=orb))
            parts.append(_P("sphere", [.14], (sgn * ex, y, sgn * ez), "#ece7ff" if sgn > 0 else "#b39ddb", metal=.3, name="Backbone", anim=orb))
    return validate_scene({"title": "DNA double helix", "environment": {"bg": "dark", "ground": "none"}, "parts": parts})


def preset_arc_reactor():
    spin = lambda s: {"type": "spin", "axis": "y", "speed": s}
    parts = [_P("torus", [1.6, .22], color="#b0bec5", metal=.9, rot=[90, 0, 0], name="Outer casing"),
             _P("ring", [1.0, 1.35, .12], color="#546e7a", metal=.8, name="Housing"),
             _P("box", [.5, .12, .22], (1.17, 0, 0), "#e0f7fa", glow=True, name="Coil", metal=.4, array={"count": 10, "axis": "y"}, anim=spin(.8)),
             _P("torus", [.75, .06], color="#80deea", glow=True, rot=[90, 0, 0], name="Inner ring", anim={"type": "pulse", "speed": 2, "amp": 1}),
             _P("sphere", [.38], color="#e0ffff", glow=True, name="Core", anim={"type": "pulse", "speed": 3, "amp": 1.5}),
             _P("cylinder", [1.55, 1.55, .08], (0, -.12, 0), "#263238", metal=.6, opacity=.85, name="Back plate")]
    return validate_scene({"title": "Arc reactor", "environment": {"bg": "dark", "ground": "floor"}, "parts": parts})


def preset_water():
    ang, bond = math.radians(104.5 / 2), 1.1
    dx, dy = bond * math.sin(ang), -bond * math.cos(ang)
    phi = math.degrees(math.atan2(-dx, dy))
    parts = [_P("sphere", [.6], (0, .35, 0), "#e53935", metal=.2, name="Oxygen"),
             _P("sphere", [.36], (dx, dy + .35, 0), "#f5f5f5", metal=.1, mirror=True, name="Hydrogen"),
             _P("cylinder", [.07, .07, bond], (dx / 2, dy / 2 + .35, 0), "#cfd8dc", rot=[0, 0, phi], mirror=True, name="Covalent bond")]
    return validate_scene({"title": "Water molecule (H2O)", "environment": {"bg": "studio", "ground": "floor"}, "parts": parts})


def _all(parts, anim):
    for p in parts:
        p.setdefault("anim", anim)
    return parts


def preset_earth_moon():
    spin = {"type": "spin", "axis": "y", "speed": .5}
    parts = [_P("sphere", [1.3], color="#2f6fd6", metal=.1, rough=.7, name="Earth", anim=spin),
             _P("sphere", [1.34], color="#ffffff", opacity=.28, name="Clouds", anim={"type": "spin", "axis": "y", "speed": .75}),
             _P("sphere", [1.5], color="#6cc1ff", opacity=.14, glow=True, name="Atmosphere"),
             _P("torus", [3.4, .01], color="#9aa7c7", opacity=.35, rot=[90, 0, 0], name="Moon orbit"),
             _P("sphere", [.36], (3.4, 0, 0), "#b8b8b8", metal=.05, rough=.95, name="Moon", anim={"type": "orbit", "axis": "y", "speed": .35}),
             _P("sphere", [.12], (2.0, .0, 0), "#ffd54f", glow=True, name="Satellite", anim={"type": "orbit", "axis": "y", "speed": -1.2})]
    return validate_scene({"title": "Earth and Moon", "environment": {"bg": "space", "ground": "none"}, "parts": parts})


def preset_rocket():
    parts = [_P("lathe", [], color="#f5f5f5", metal=.3, name="Body", points=[[0, -1.5], [.5, -1.5], [.5, 1.0]]),
             _P("lathe", [], color="#d32f2f", metal=.3, name="Nose cone", points=[[.5, 1.0], [.38, 1.5], [.15, 2.0], [0, 2.2]]),
             _P("box", [.06, .9, .55], (.62, -1.0, 0), "#d32f2f", name="Fin", array={"count": 4, "axis": "y"}),
             _P("torus", [.2, .045], (0, .5, .5), "#90a4ae", metal=.8, name="Window frame"),
             _P("sphere", [.17], (0, .5, .5), "#4fc3f7", glow=True, name="Window"),
             _P("cone", [.26, .4], (0, -1.7, 0), "#455a64", metal=.8, name="Nozzle"),
             _P("cone", [.2, 1.0], (0, -2.35, 0), "#ff9800", rot=[180, 0, 0], glow=True, opacity=.85, name="Flame",
                anim={"type": "pulse", "speed": 14, "amp": 1.2})]
    return validate_scene({"title": "Rocket", "environment": {"bg": "dark", "ground": "floor"}, "parts": _all(parts, {"type": "bob", "axis": "y", "speed": 2, "amp": .6})})


def _gear_points(n, r, tooth):
    pts, step = [], 2 * math.pi / n
    for i in range(n):
        for frac, rad in ((0, r - tooth), (.2, r + tooth), (.5, r + tooth), (.7, r - tooth)):
            a = (i + frac) * step
            pts.append([round(rad * math.cos(a), 4), round(rad * math.sin(a), 4)])
    return pts


def preset_gears():
    g1 = {"type": "spin", "axis": "z", "speed": 1.0}
    g2 = {"type": "spin", "axis": "z", "speed": -2.0}
    parts = [_P("extrude", [.35], (-.75, 0, 0), "#ffb300", metal=.85, rough=.3, rot=[0, 0, -10.5], name="Big gear (12 teeth)", points=_gear_points(12, 1.0, .09), anim=g1),
             _P("extrude", [.35], (.75, 0, 0), "#29b6f6", metal=.85, rough=.3, rot=[0, 0, 9], name="Small gear (6 teeth)", points=_gear_points(6, .5, .09), anim=g2),
             _P("cylinder", [.14, .14, .7], (-.75, 0, 0), "#cfd8dc", metal=.9, rot=[90, 0, 0], name="Axle 1"),
             _P("cylinder", [.1, .1, .7], (.75, 0, 0), "#cfd8dc", metal=.9, rot=[90, 0, 0], name="Axle 2"),
             _P("box", [3.6, .12, 1.4], (0, -1.25, 0), "#37474f", metal=.5, name="Base plate")]
    return validate_scene({"title": "Gear train (2:1)", "environment": {"bg": "studio", "ground": "floor"}, "parts": parts})


_ALIASES = {"solar system": "🪐 Solar system", "planets": "🪐 Solar system", "atom": "⚛️ Carbon atom", "carbon atom": "⚛️ Carbon atom",
            "dna": "🧬 DNA helix", "dna helix": "🧬 DNA helix", "arc reactor": "⚡ Arc reactor", "water molecule": "💧 Water molecule",
            "h2o": "💧 Water molecule", "earth and moon": "🌍 Earth & Moon", "earth moon": "🌍 Earth & Moon", "earth": "🌍 Earth & Moon",
            "rocket": "🚀 Rocket", "gears": "⚙️ Gears", "gear train": "⚙️ Gears", "gear": "⚙️ Gears"}


def preset_for_text(text):
    """'a solar system' / 'DNA model' -> preset label (instant, no AI). Longer, specific requests go to the AI instead."""
    t = re.sub(r"[^a-z0-9& ]+", " ", (text or "").lower()).replace("&", "and")
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"^(a|an|the|my)\s+", "", t)
    t = re.sub(r"\s+(3d\s+)?(model|animation|simulation)$", "", t)
    return _ALIASES.get(t)


def detail_for_text(text):
    """Pulls 'ultra detailed' / 'simple' out of the request -> (clean text, detail level)."""
    low = (text or "").lower()
    detail = "Ultra" if re.search(r"\b(ultra|extremely|very|highly|super)\s+detailed\b|\bultra\b|\bhigh\s+detail\b", low) else \
        "Simple" if re.search(r"\bsimple\b|\bbasic\b|\blow\s+poly\b", low) else "Detailed"
    clean = re.sub(r"\b(ultra|extremely|very|highly|super)\s+detailed\b|\bhigh\s+detail\b", "", text or "", flags=re.I)
    return re.sub(r"\s+", " ", clean).strip() or (text or ""), detail


def latest_scene(user):
    items = list_scenes(user)
    return items[0] if items else None


PRESETS = {"🪐 Solar system": preset_solar_system, "⚛️ Carbon atom": preset_atom, "🧬 DNA helix": preset_dna,
           "⚡ Arc reactor": preset_arc_reactor, "💧 Water molecule": preset_water,
           "🌍 Earth & Moon": preset_earth_moon, "🚀 Rocket": preset_rocket, "⚙️ Gears": preset_gears}


# ----------------------------------------------------------------- storage
def _dir(user):
    p = os.path.join(ROOT, "".join(c for c in user if c.isalnum() or c in "_-") or "user")
    os.makedirs(p, exist_ok=True)
    return p


def save_scene(user, prompt, scene):
    name = f"{datetime.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:5]}.json"
    json.dump({"prompt": prompt, "created": datetime.now().isoformat(timespec="seconds"), "scene": scene},
              open(os.path.join(_dir(user), name), "w", encoding="utf-8"), indent=1)
    return name


def load_scene(user, name):
    if not name or os.path.basename(name) != name:
        return None
    try:
        return json.load(open(os.path.join(_dir(user), name), encoding="utf-8"))
    except Exception:
        return None


def list_scenes(user):
    out = []
    for f in sorted(os.listdir(_dir(user)), reverse=True):
        d = load_scene(user, f)
        if d and d.get("scene", {}).get("parts"):
            out.append({"file": f, **d})
    return out


def delete_scene(user, name):
    if os.path.basename(name) == name:
        try:
            os.remove(os.path.join(_dir(user), name))
        except OSError:
            pass


def export_all_json_zip(user):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for it in list_scenes(user):
            z.writestr(it["file"], json.dumps({k: it[k] for k in ("prompt", "created", "scene")}, indent=1))
    return buf.getvalue()


# ----------------------------------------------------------------- mesh export (OBJ / STL / GLB)
def _np():
    import numpy as np
    return np


def _lathe(profile, seg=24):
    v, f, n = [], [], len(profile)
    for r, y in profile:
        for s in range(seg):
            a = 2 * math.pi * s / seg
            v.append((r * math.sin(a), y, r * math.cos(a)))      # same convention as three.js
    for i in range(n - 1):
        for s in range(seg):
            a, b = i * seg + s, i * seg + (s + 1) % seg
            c, d = (i + 1) * seg + s, (i + 1) * seg + (s + 1) % seg
            f += [(a, c, b), (b, c, d)]
    return v, f


def _arc(r, a0, a1, y0, steps):
    return [(max(0.0, r * math.cos(a0 + (a1 - a0) * i / steps)) if abs(math.cos(a0 + (a1 - a0) * i / steps)) > 1e-9 else 0.0,
             y0 + r * math.sin(a0 + (a1 - a0) * i / steps)) for i in range(steps + 1)]


def _box(w, h, d):
    x, y, z = w / 2, h / 2, d / 2
    v = [(-x, -y, -z), (x, -y, -z), (x, y, -z), (-x, y, -z), (-x, -y, z), (x, -y, z), (x, y, z), (-x, y, z)]
    f = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (3, 7, 6), (3, 6, 2), (0, 4, 7), (0, 7, 3), (1, 2, 6), (1, 6, 5)]
    return v, f


def _poly(kind, r):
    if kind == "tetrahedron":
        v = [(1, 1, 1), (-1, -1, 1), (-1, 1, -1), (1, -1, -1)]
        f = [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)]
    elif kind == "octahedron":
        v = [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)]
        f = [(0, 2, 4), (0, 4, 3), (0, 3, 5), (0, 5, 2), (1, 4, 2), (1, 3, 4), (1, 5, 3), (1, 2, 5)]
    else:
        t = (1 + math.sqrt(5)) / 2
        v = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t), (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
        f = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
             (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
    out = []
    for x, y, z in v:
        k = r / math.sqrt(x * x + y * y + z * z)
        out.append((x * k, y * k, z * k))
    return out, f


def _torus(R, r, nu=32, nv=12):
    v, f = [], []
    for i in range(nu):
        u = 2 * math.pi * i / nu
        for j in range(nv):
            w = 2 * math.pi * j / nv
            v.append(((R + r * math.cos(w)) * math.cos(u), (R + r * math.cos(w)) * math.sin(u), r * math.sin(w)))
    for i in range(nu):
        for j in range(nv):
            a, b = i * nv + j, i * nv + (j + 1) % nv
            c, d = ((i + 1) % nu) * nv + j, ((i + 1) % nu) * nv + (j + 1) % nv
            f += [(a, b, c), (b, d, c)]
    return v, f


def _ear_clip(pts):
    """Triangulates a simple polygon (list of (x,y)) -> list of index triples."""
    n = len(pts)
    area = sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))
    idx = list(range(n)) if area > 0 else list(range(n))[::-1]
    tris, guard = [], 0

    def inside(p, a, b, c):
        def s(p1, p2, p3):
            return (p1[0] - p3[0]) * (p2[1] - p3[1]) - (p2[0] - p3[0]) * (p1[1] - p3[1])
        d1, d2, d3 = s(p, a, b), s(p, b, c), s(p, c, a)
        return not ((d1 < 0 or d2 < 0 or d3 < 0) and (d1 > 0 or d2 > 0 or d3 > 0))
    while len(idx) > 3 and guard < 5000:
        guard += 1
        for k in range(len(idx)):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            a, b, c = pts[i0], pts[i1], pts[i2]
            if (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]) <= 1e-12:
                continue
            if any(inside(pts[j], a, b, c) for j in idx if j not in (i0, i1, i2)):
                continue
            tris.append((i0, i1, i2))
            idx.pop(k)
            break
        else:
            break
    if len(idx) == 3:
        tris.append(tuple(idx))
    return tris


def _extrude(pts, depth):
    n, h = len(pts), depth / 2
    v = [(x, y, -h) for x, y in pts] + [(x, y, h) for x, y in pts]
    f = []
    for a, b, c in _ear_clip(pts):
        f.append((a, c, b))
        f.append((a + n, b + n, c + n))
    for i in range(n):
        j = (i + 1) % n
        f += [(i, j, i + n), (j, j + n, i + n)]
    return v, f


def _catmull(path, per=8):
    p = [path[0]] + list(path) + [path[-1]]
    out = []
    for i in range(1, len(p) - 2):
        for s in range(per):
            t = s / per
            out.append(tuple(.5 * ((2 * p[i][k]) + (-p[i - 1][k] + p[i + 1][k]) * t + (2 * p[i - 1][k] - 5 * p[i][k] + 4 * p[i + 1][k] - p[i + 2][k]) * t * t
                                   + (-p[i - 1][k] + 3 * p[i][k] - 3 * p[i + 1][k] + p[i + 2][k]) * t ** 3) for k in range(3)))
    out.append(tuple(path[-1]))
    return out


def _tube(path, radius, sides=8):
    c = _catmull(path)
    v, f = [], []
    ref = (0.0, 1.0, 0.0)
    for i, p in enumerate(c):
        q = c[min(i + 1, len(c) - 1)]
        o = c[max(i - 1, 0)]
        t = [q[k] - o[k] for k in range(3)]
        ln = math.sqrt(sum(x * x for x in t)) or 1.0
        t = [x / ln for x in t]
        if abs(t[1]) > .95:
            ref = (1.0, 0.0, 0.0)
        nrm = [ref[1] * t[2] - ref[2] * t[1], ref[2] * t[0] - ref[0] * t[2], ref[0] * t[1] - ref[1] * t[0]]
        nl = math.sqrt(sum(x * x for x in nrm)) or 1.0
        nrm = [x / nl for x in nrm]
        bn = [t[1] * nrm[2] - t[2] * nrm[1], t[2] * nrm[0] - t[0] * nrm[2], t[0] * nrm[1] - t[1] * nrm[0]]
        for s in range(sides):
            a = 2 * math.pi * s / sides
            v.append(tuple(p[k] + radius * (math.cos(a) * nrm[k] + math.sin(a) * bn[k]) for k in range(3)))
    m = len(c)
    for i in range(m - 1):
        for s in range(sides):
            a, b = i * sides + s, i * sides + (s + 1) % sides
            cc, d = (i + 1) * sides + s, (i + 1) * sides + (s + 1) % sides
            f += [(a, b, cc), (b, d, cc)]
    for ring, flip in ((0, True), ((m - 1) * sides, False)):
        centre = len(v)
        pc = c[0] if ring == 0 else c[-1]
        v.append(pc)
        for s in range(sides):
            a, b = ring + s, ring + (s + 1) % sides
            f.append((centre, b, a) if flip else (centre, a, b))
    return v, f


def _geometry(p):
    s, q, sh = p["size"], p.get("points") or [], p["shape"]
    if sh == "box":
        return _box(*s)
    if sh == "sphere":
        return _lathe(_arc(s[0], -math.pi / 2, math.pi / 2, 0, 16), 24)
    if sh == "hemisphere":
        return _lathe([(0.0, 0.0)] + _arc(s[0], 0, math.pi / 2, 0, 8), 24)
    if sh == "cylinder":
        return _lathe([(0.0, -s[2] / 2), (s[1], -s[2] / 2), (s[0], s[2] / 2), (0.0, s[2] / 2)], 32)
    if sh == "cone":
        return _lathe([(0.0, -s[1] / 2), (s[0], -s[1] / 2), (0.0, s[1] / 2)], 32)
    if sh == "pyramid":
        return _lathe([(0.0, -s[1] / 2), (s[0], -s[1] / 2), (0.0, s[1] / 2)], 4)
    if sh == "prism":
        return _lathe([(0.0, -s[1] / 2), (s[0], -s[1] / 2), (s[0], s[1] / 2), (0.0, s[1] / 2)], int(s[2]))
    if sh == "capsule":
        r, L = s
        return _lathe(_arc(r, -math.pi / 2, 0, -L / 2, 8) + _arc(r, 0, math.pi / 2, L / 2, 8), 24)
    if sh == "torus":
        return _torus(s[0], s[1])
    if sh == "ring":
        a, b, t = s[0], s[1], s[2] / 2
        return _lathe([(a, -t), (b, -t), (b, t), (a, t), (a, -t)], 48)
    if sh == "plane":
        return [(-s[0] / 2, -s[1] / 2, 0), (s[0] / 2, -s[1] / 2, 0), (s[0] / 2, s[1] / 2, 0), (-s[0] / 2, s[1] / 2, 0)], [(0, 1, 2), (0, 2, 3)]
    if sh in ("tetrahedron", "octahedron", "icosahedron"):
        return _poly(sh, s[0])
    if sh == "lathe":
        return _lathe([tuple(x) for x in q], 32)
    if sh == "tube":
        return _tube([tuple(x) for x in q], s[0])
    if sh == "extrude":
        return _extrude([tuple(x) for x in q], s[0])
    return [], []


def _rot(axis, a):
    c, s = math.cos(a), math.sin(a)
    m = {"x": [[1, 0, 0, 0], [0, c, -s, 0], [0, s, c, 0], [0, 0, 0, 1]],
         "y": [[c, 0, s, 0], [0, 1, 0, 0], [-s, 0, c, 0], [0, 0, 0, 1]],
         "z": [[c, -s, 0, 0], [s, c, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]}[axis]
    return _np().array(m, dtype="float64")


def _instances(scene):
    np = _np()
    for pi, p in enumerate(scene["parts"]):
        arr = p.get("array")
        n, ax = (arr["count"], arr["axis"]) if arr else (1, "y")
        for mir in ([False, True] if p.get("mirror") and abs(p["pos"][0]) > .001 else [False]):
            sg = -1 if mir else 1
            rx, ry, rz = (math.radians(p["rot"][0]), sg * math.radians(p["rot"][1]), sg * math.radians(p["rot"][2]))
            M = _rot("x", rx) @ _rot("y", ry) @ _rot("z", rz)
            M[:3, 3] = [sg * p["pos"][0], p["pos"][1], p["pos"][2]]
            for k in range(n):
                yield pi, p, (_rot(ax, 2 * math.pi * k / n) @ M if arr else M)


def _signed_volume(V, F):
    return float(sum(V[a] @ _np().cross(V[b], V[c]) for a, b, c in F) / 6.0)


def build_mesh(scene):
    """-> list of (part_index, part, vertices Nx3 float array, faces Mx3 int array) with degenerate triangles removed
    and every closed solid wound outward."""
    np = _np()
    cache, out = {}, []
    for pi, p, M in _instances(scene):
        if pi not in cache:
            v, f = _geometry(p)
            V, F = np.array(v, dtype="float64").reshape(-1, 3), np.array(f, dtype="int64").reshape(-1, 3)
            if len(F) and p["shape"] != "plane" and _signed_volume(V, F) < 0:
                F = F[:, [0, 2, 1]]
            cache[pi] = (V, F)
        V, F = cache[pi]
        W = (np.hstack([V, np.ones((len(V), 1))]) @ M.T)[:, :3]
        out.append((pi, p, W, F))
    return out


def _tris(W, F):
    T = W[F]
    area = np_norm(np_cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]))
    return T[area > 1e-10]


def np_cross(a, b):
    return _np().cross(a, b)


def np_norm(a):
    return _np().linalg.norm(a, axis=1)


def to_obj(scene):
    """-> (obj_text, mtl_text)"""
    lines, mtl, base, mats = ["# Jarvis 3D Studio", "mtllib model.mtl"], [], 1, {}
    for pi, p, W, F in build_mesh(scene):
        key = (p["color"], p.get("opacity", 1))
        if key not in mats:
            mats[key] = f"m{len(mats)}"
            r, g, b = (int(p["color"][i:i + 2], 16) / 255 for i in (1, 3, 5))
            mtl += [f"newmtl {mats[key]}", f"Kd {r:.3f} {g:.3f} {b:.3f}", f"d {p.get('opacity', 1):.2f}", "illum 2", ""]
        lines += [f"o {p['name'].replace(' ', '_')}_{pi}", f"usemtl {mats[key]}"]
        lines += [f"v {x:.5f} {y:.5f} {z:.5f}" for x, y, z in W]
        lines += [f"f {a + base} {b + base} {c + base}" for a, b, c in F]
        base += len(W)
    return "\n".join(lines) + "\n", "\n".join(mtl)


def to_obj_zip(scene):
    obj, mtl = to_obj(scene)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("model.obj", obj)
        z.writestr("model.mtl", mtl)
    return buf.getvalue()


def to_stl(scene, height_mm=60.0):
    """Binary STL for 3D printing: Z-up, sitting on the bed (z=0), scaled so the model is `height_mm` tall."""
    np = _np()
    tris = [_tris(W, F) for _pi, _p, W, F in build_mesh(scene)]
    T = np.concatenate([t for t in tris if len(t)]) if tris else np.zeros((0, 3, 3))
    if not len(T):
        raise ValueError("nothing to export")
    T = np.stack([T[..., 0], -T[..., 2], T[..., 1]], axis=-1)                      # Y-up -> Z-up
    T = T - np.array([0, 0, T[..., 2].min()])
    T = T * (height_mm / max(float(T[..., 2].max()), 1e-6))
    N = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    N = N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
    rec = np.zeros(len(T), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    rec["n"], rec["v"] = N, T
    return b"Jarvis 3D Studio binary STL".ljust(80, b" ") + struct.pack("<I", len(T)) + rec.tobytes()


def _lin(c):
    c = c / 255
    return c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4


def to_glb(scene):
    """glTF 2.0 binary - opens in Blender, Windows 3D Viewer, Quick Look, web viewers and AR."""
    np = _np()
    groups = {}
    for pi, p, W, F in build_mesh(scene):
        T = _tris(W, F)
        if not len(T):
            continue
        key = (p["color"], round(p["metal"], 2), round(p.get("rough", .55 - p["metal"] * .35), 2), p.get("opacity", 1), p["glow"])
        groups.setdefault(key, []).append(T.reshape(-1, 3))
    if not groups:
        raise ValueError("nothing to export")
    bin_, views, accs, mats, prims = bytearray(), [], [], [], []
    for mi, (key, chunks) in enumerate(groups.items()):
        P = np.concatenate(chunks).astype("<f4")
        idx = np.arange(len(P), dtype="<u4")
        off = len(bin_)
        bin_ += P.tobytes()
        views.append({"buffer": 0, "byteOffset": off, "byteLength": P.nbytes, "target": 34962})
        accs.append({"bufferView": len(views) - 1, "componentType": 5126, "count": len(P), "type": "VEC3",
                     "min": [float(x) for x in P.min(0)], "max": [float(x) for x in P.max(0)]})
        pos_acc = len(accs) - 1
        off = len(bin_)
        bin_ += idx.tobytes()
        views.append({"buffer": 0, "byteOffset": off, "byteLength": idx.nbytes, "target": 34963})
        accs.append({"bufferView": len(views) - 1, "componentType": 5125, "count": len(idx), "type": "SCALAR"})
        col, metal, rough, opac, glow = key
        rgb = [_lin(int(col[i:i + 2], 16)) for i in (1, 3, 5)]
        m = {"name": f"mat{mi}", "doubleSided": True,
             "pbrMetallicRoughness": {"baseColorFactor": rgb + [opac], "metallicFactor": metal, "roughnessFactor": rough}}
        if glow:
            m["emissiveFactor"] = rgb
        if opac < 1:
            m["alphaMode"] = "BLEND"
        mats.append(m)
        prims.append({"attributes": {"POSITION": pos_acc}, "indices": pos_acc + 1, "material": mi})
        while len(bin_) % 4:
            bin_.append(0)
    doc = {"asset": {"version": "2.0", "generator": "Jarvis 3D Studio"}, "scene": 0, "scenes": [{"nodes": [0]}],
           "nodes": [{"mesh": 0, "name": scene.get("title", "model")}], "meshes": [{"primitives": prims}],
           "materials": mats, "accessors": accs, "bufferViews": views, "buffers": [{"byteLength": len(bin_)}]}
    j = json.dumps(doc, separators=(",", ":")).encode()
    j += b" " * (-len(j) % 4)
    total = 12 + 8 + len(j) + 8 + len(bin_)
    return (struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<I4s", len(j), b"JSON") + j
            + struct.pack("<I4s", len(bin_), b"BIN\x00") + bytes(bin_))


# ----------------------------------------------------------------- viewer
_VIEWER = r'''
<style>
#w button{background:rgba(0,0,0,.55);color:#fff;border:1px solid rgba(255,255,255,.25);border-radius:8px;padding:4px 8px;margin-left:4px;font:13px sans-serif;cursor:pointer}
#w button.on{background:__ACC__;color:#1a1005}
#bar{position:absolute;right:8px;top:6px;z-index:3;display:flex;flex-wrap:wrap;justify-content:flex-end;max-width:70%}
#ex{width:110px;vertical-align:middle;margin-left:6px}
#panel{position:absolute;left:8px;top:32px;z-index:4;max-height:70%;overflow:auto;background:rgba(0,0,0,.72);color:#fff;font:12px sans-serif;padding:6px 8px;border-radius:10px;display:none}
#panel label{display:block;white-space:nowrap;padding:1px 0}
#info{position:absolute;left:12px;bottom:8px;z-index:3;color:#fff;font:600 13px monospace;text-shadow:0 1px 3px #000}
</style>
<div id="w" style="width:100%;height:__H__px;border-radius:14px;overflow:hidden;position:relative;background:#030201">
 <div id="t" style="position:absolute;left:12px;top:8px;color:__ACC__;font:600 13px monospace;z-index:3;max-width:45%">__TITLE__</div>
 <div id="bar"><button id="b_auto" title="Auto-rotate">⟳</button><button id="b_play" title="Pause animation">⏯</button><button id="b_wire" title="Wireframe">▦</button>
  <button id="b_parts" title="Parts list - hide / show">📋</button><button id="b_bg" title="Background">🎨</button><button id="b_shot" title="Save picture">📷</button><button id="b_full" title="Fullscreen">⤢</button><button id="b_home" title="Reset view">⌂</button>
  <span style="color:#fff;font:12px sans-serif;margin-left:6px">💥<input id="ex" type="range" min="0" max="100" value="0"></span></div>
 <div id="panel"></div>
 <div id="info">drag = rotate · right-drag / 2 fingers = move · scroll / pinch = zoom · tap a part = name</div>
</div>
<script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"></script>
<script>
(function(){
const S=__SCENE__,ACC="__ACC__",box=document.getElementById('w'),$=id=>document.getElementById(id);
if(!window.THREE){box.innerHTML='<div style="color:#fff;padding:20px;font:14px sans-serif">3D viewer needs internet (three.js from cdnjs).</div>';return;}
try{
const ENV=S.environment||{},rad=Math.PI/180;
const BGS={dark:["#1a0f06","#030201"],studio:["#f1f4f8","#8f9aab"],space:["#0b1130","#000000"],sunset:["#ff9a5a","#2a0f3a"]},bgn=Object.keys(BGS);let bgi=Math.max(0,bgn.indexOf(ENV.bg||"dark"));
const W=()=>box.clientWidth||600,H=()=>box.clientHeight||400;
const scene=new THREE.Scene(),cam=new THREE.PerspectiveCamera(45,W()/H(),.05,500);
const ren=new THREE.WebGLRenderer({antialias:true,alpha:true,preserveDrawingBuffer:true});ren.setSize(W(),H());ren.setPixelRatio(Math.min(2,window.devicePixelRatio||1));
ren.shadowMap.enabled=true;ren.shadowMap.type=THREE.PCFSoftShadowMap;box.insertBefore(ren.domElement,box.firstChild);
scene.add(new THREE.AmbientLight(0xffffff,.5));scene.add(new THREE.HemisphereLight(0xffffff,0x443322,.35));
const sun=new THREE.DirectionalLight(0xffffff,.95);sun.position.set(4,7,5);sun.castShadow=true;scene.add(sun);
const rim=new THREE.DirectionalLight(0xffb070,.5);rim.position.set(-5,2,-4);scene.add(rim);
const g=new THREE.Group();scene.add(g);const items=[],glows=[],meshes=[];
function geo(p){const s=p.size,q=p.points||[],V2=v=>new THREE.Vector2(v[0],v[1]);switch(p.shape){
 case'box':return new THREE.BoxGeometry(s[0],s[1],s[2]);case'sphere':return new THREE.SphereGeometry(s[0],32,20);
 case'hemisphere':return new THREE.SphereGeometry(s[0],32,12,0,Math.PI*2,0,Math.PI/2);
 case'cylinder':return new THREE.CylinderGeometry(s[0],s[1],s[2],32);case'cone':return new THREE.ConeGeometry(s[0],s[1],32);
 case'pyramid':return new THREE.ConeGeometry(s[0],s[1],4);case'prism':return new THREE.CylinderGeometry(s[0],s[0],s[1],Math.round(s[2]));
 case'capsule':{const r=s[0],L=s[1],pts=[];for(let i=0;i<=8;i++){const a=-Math.PI/2+Math.PI/2*i/8;pts.push(new THREE.Vector2(Math.max(0,r*Math.cos(a)),-L/2+r*Math.sin(a)));}
  for(let i=0;i<=8;i++){const a=Math.PI/2*i/8;pts.push(new THREE.Vector2(r*Math.cos(a),L/2+r*Math.sin(a)));}return new THREE.LatheGeometry(pts,28);}
 case'torus':return new THREE.TorusGeometry(s[0],s[1],14,40);
 case'ring':{const a=s[0],b=s[1],t=s[2]/2;return new THREE.LatheGeometry([[a,-t],[b,-t],[b,t],[a,t],[a,-t]].map(V2),48);}
 case'plane':return new THREE.PlaneGeometry(s[0],s[1]);
 case'icosahedron':return new THREE.IcosahedronGeometry(s[0],0);case'octahedron':return new THREE.OctahedronGeometry(s[0],0);case'tetrahedron':return new THREE.TetrahedronGeometry(s[0],0);
 case'lathe':return new THREE.LatheGeometry(q.map(V2),32);
 case'tube':return new THREE.TubeGeometry(new THREE.CatmullRomCurve3(q.map(v=>new THREE.Vector3(v[0],v[1],v[2]))),Math.min(240,q.length*10),s[0],10,false);
 case'extrude':{const e=new THREE.ExtrudeGeometry(new THREE.Shape(q.map(V2)),{depth:s[0],bevelEnabled:false});e.translate(0,0,-s[0]/2);return e;}
 default:return new THREE.SphereGeometry(.3,12,8);}}
const DS=['hemisphere','plane','lathe','ring','tube','extrude'];
function mat(p){const o=p.opacity==null?1:p.opacity;return new THREE.MeshStandardMaterial({color:p.color,metalness:p.metal,roughness:p.rough==null?.55-p.metal*.35:p.rough,
 emissive:p.glow?p.color:0x000000,emissiveIntensity:p.glow?1:0,transparent:o<1,opacity:o,side:(DS.indexOf(p.shape)>=0||o<1)?THREE.DoubleSide:THREE.FrontSide});}
function halo(){const c=document.createElement('canvas');c.width=c.height=64;const x=c.getContext('2d'),gr=x.createRadialGradient(32,32,0,32,32,32);
 gr.addColorStop(0,'rgba(255,255,255,.9)');gr.addColorStop(.35,'rgba(255,255,255,.25)');gr.addColorStop(1,'rgba(255,255,255,0)');x.fillStyle=gr;x.fillRect(0,0,64,64);return new THREE.CanvasTexture(c);}
const haloTex=halo();
function addInst(p,mir,k){
 const ex=new THREE.Group(),inst=new THREE.Group(),orb=new THREE.Group(),pg=new THREE.Group();
 p._g=p._g||geo(p);p._m=p._m||mat(p);
 const mesh=new THREE.Mesh(p._g,p._m);mesh.castShadow=!p.glow&&(p.opacity==null||p.opacity>.6);mesh.receiveShadow=true;mesh.userData.name=p.name||p.shape;
 pg.position.set(mir?-p.pos[0]:p.pos[0],p.pos[1],p.pos[2]);pg.rotation.set(p.rot[0]*rad,(mir?-1:1)*p.rot[1]*rad,(mir?-1:1)*p.rot[2]*rad);
 if(p.glow&&p.shape!=='plane'){p._gb=p._gb||(p._g.computeBoundingSphere(),p._g.boundingSphere.radius);const sp=new THREE.Sprite(new THREE.SpriteMaterial({map:haloTex,color:p.color,blending:THREE.AdditiveBlending,transparent:true,opacity:.55,depthWrite:false}));
  sp.scale.setScalar(Math.max(.25,p._gb*4));mesh.add(sp);}
 pg.add(mesh);orb.add(pg);inst.add(orb);ex.add(inst);g.add(ex);
 if(p.array)inst.rotation[p.array.axis||'y']=2*Math.PI*k/p.array.count;
 items.push({ex,inst,orb,pg,mesh,p,base:pg.position.clone(),rot0:pg.rotation.clone()});meshes.push(mesh);}
S.parts.forEach(p=>{const n=p.array?p.array.count:1;for(let k=0;k<n;k++){addInst(p,false,k);if(p.mirror&&Math.abs(p.pos[0])>.001)addInst(p,true,k);}});
g.updateMatrixWorld(true);
const bb=new THREE.Box3().setFromObject(g),c=bb.getCenter(new THREE.Vector3()),sz=bb.getSize(new THREE.Vector3()),m=Math.max(sz.x,sz.y,sz.z)||4;
g.position.sub(c);g.updateMatrixWorld(true);
items.forEach(it=>{const b=new THREE.Box3().setFromObject(it.mesh).getCenter(new THREE.Vector3());it.dir=b.length()>1e-4?b.normalize():new THREE.Vector3(0,1,0);});
const gy=-sz.y/2-.01;
if(ENV.ground!=='none'){const sh=new THREE.Mesh(new THREE.PlaneGeometry(m*6,m*6),new THREE.ShadowMaterial({opacity:.32}));sh.rotation.x=-Math.PI/2;sh.position.y=gy;sh.receiveShadow=true;scene.add(sh);
 if(ENV.ground==='floor'){const fl=new THREE.Mesh(new THREE.CircleGeometry(m*1.5,64),new THREE.MeshStandardMaterial({color:0x222831,metalness:.6,roughness:.35,transparent:true,opacity:.85}));fl.rotation.x=-Math.PI/2;fl.position.y=gy-.005;fl.receiveShadow=true;scene.add(fl);}
 else{const gr=new THREE.GridHelper(m*2.4,24,0xff9a1f,0x553311);gr.position.y=gy;gr.material.transparent=true;gr.material.opacity=.55;scene.add(gr);}}
sun.position.set(m*.8,m*1.4,m);const sc=sun.shadow.camera;sc.left=sc.bottom=-m*1.4;sc.right=sc.top=m*1.4;sc.near=.1;sc.far=m*8;sun.shadow.mapSize.set(1024,1024);
const sp=[];for(let i=0;i<500;i++){const u=Math.random()*2*Math.PI,v=Math.acos(2*Math.random()-1),r=m*9;sp.push(r*Math.sin(v)*Math.cos(u),r*Math.cos(v),r*Math.sin(v)*Math.sin(u));}
const sg=new THREE.BufferGeometry();sg.setAttribute('position',new THREE.Float32BufferAttribute(sp,3));
const stars=new THREE.Points(sg,new THREE.PointsMaterial({color:0xffffff,size:m*.02,sizeAttenuation:true}));scene.add(stars);
function setBg(){const k=bgn[bgi],cc=BGS[k];box.style.background="radial-gradient(ellipse at center,"+cc[0]+","+cc[1]+")";stars.visible=(k==='space'||k==='dark');$('t').style.color=k==='studio'?'#1a2030':ACC;}
setBg();
let th=.6,ph=1.25,dist=m*2.1,tgt=new THREE.Vector3(),auto=ENV.autorotate!==false,autoWanted=auto,playing=true,wire=false,tmr=null;const home={th,ph,dist};
const minD=m*.25,maxD=m*7,clampD=d=>Math.max(minD,Math.min(maxD,d));
function place(){cam.position.set(tgt.x+dist*Math.sin(ph)*Math.sin(th),tgt.y+dist*Math.cos(ph),tgt.z+dist*Math.sin(ph)*Math.cos(th));cam.lookAt(tgt);}
function pan(dx,dy){cam.updateMatrix();const k=dist*.0016,r=new THREE.Vector3().setFromMatrixColumn(cam.matrix,0),u=new THREE.Vector3().setFromMatrixColumn(cam.matrix,1);tgt.addScaledVector(r,-dx*k).addScaledVector(u,dy*k);}
const el=ren.domElement,ptrs=new Map();let moved=0,pd=0;el.style.touchAction='none';el.addEventListener('contextmenu',e=>e.preventDefault());
const stopAuto=()=>{auto=false;clearTimeout(tmr);};const resumeAuto=()=>{clearTimeout(tmr);if(autoWanted)tmr=setTimeout(()=>{auto=true;},3000);};
el.addEventListener('pointerdown',e=>{el.setPointerCapture(e.pointerId);ptrs.set(e.pointerId,{x:e.clientX,y:e.clientY,b:e.button});moved=0;stopAuto();
 if(ptrs.size===2){const[a,b]=[...ptrs.values()];pd=Math.hypot(a.x-b.x,a.y-b.y);}});
el.addEventListener('pointermove',e=>{const p=ptrs.get(e.pointerId);if(!p)return;const dx=e.clientX-p.x,dy=e.clientY-p.y;moved+=Math.abs(dx)+Math.abs(dy);p.x=e.clientX;p.y=e.clientY;
 if(ptrs.size===1){if(e.shiftKey||p.b===2)pan(dx,dy);else{th-=dx*.01;ph=Math.max(.05,Math.min(Math.PI-.05,ph-dy*.01));}}
 else if(ptrs.size===2){const[a,b]=[...ptrs.values()],d=Math.hypot(a.x-b.x,a.y-b.y);if(pd)dist=clampD(dist*pd/d);pd=d;pan(dx/2,dy/2);}});
const ray=new THREE.Raycaster(),ndc=new THREE.Vector2();let hl=null;
function pick(e){const r=el.getBoundingClientRect();ndc.set((e.clientX-r.left)/r.width*2-1,-((e.clientY-r.top)/r.height)*2+1);ray.setFromCamera(ndc,cam);
 const h=ray.intersectObjects(meshes,false)[0];if(hl){hl.m.emissive.setHex(hl.e);hl.m.emissiveIntensity=hl.i;hl=null;}
 if(h){const mm=h.object.material;hl={m:mm,e:mm.emissive.getHex(),i:mm.emissiveIntensity};mm.emissive.setHex(0xffffff);mm.emissiveIntensity=.35;$('info').textContent='🔹 '+h.object.userData.name;}
 else $('info').textContent=HELP;}
const up=e=>{if(!ptrs.has(e.pointerId))return;ptrs.delete(e.pointerId);if(ptrs.size===0){if(moved<6&&e.type==='pointerup')pick(e);resumeAuto();}};
el.addEventListener('pointerup',up);el.addEventListener('pointercancel',up);
el.addEventListener('wheel',e=>{e.preventDefault();stopAuto();dist=clampD(dist*(1+e.deltaY*.001));resumeAuto();},{passive:false});
const HELP='drag = rotate · right-drag / 2 fingers = move · scroll / pinch = zoom · tap a part = name',nm=it=>it.p.name||it.p.shape;
$('info').textContent='📐 '+sz.x.toFixed(1)+' × '+sz.y.toFixed(1)+' × '+sz.z.toFixed(1)+' units · '+S.parts.length+' parts · '+HELP;
{const pn=$('panel'),names=[...new Set(items.map(nm))];
 const mk=(t,f)=>{const b=document.createElement('button');b.textContent=t;b.onclick=f;return b;};
 const setAll=v=>{pn.querySelectorAll('input').forEach(c=>{c.checked=v;});items.forEach(it=>{it.ex.visible=v;});};
 pn.appendChild(mk('show all',()=>setAll(true)));pn.appendChild(mk('hide all',()=>setAll(false)));
 names.forEach(n=>{const l=document.createElement('label'),c=document.createElement('input');c.type='checkbox';c.checked=true;
  c.onchange=()=>{items.forEach(it=>{if(nm(it)===n)it.ex.visible=c.checked;});};l.appendChild(c);l.appendChild(document.createTextNode(' '+n));pn.appendChild(l);});
 $('b_parts').onclick=()=>{pn.style.display=pn.style.display==='block'?'none':'block';};}
const tog=(id,on)=>$(id).classList.toggle('on',on);tog('b_auto',auto);tog('b_play',playing);
$('b_auto').onclick=()=>{autoWanted=!autoWanted;auto=autoWanted;tog('b_auto',auto);};
$('b_play').onclick=()=>{playing=!playing;tog('b_play',playing);};
$('b_wire').onclick=()=>{wire=!wire;items.forEach(it=>{it.p._m.wireframe=wire;});tog('b_wire',wire);};
$('b_bg').onclick=()=>{bgi=(bgi+1)%bgn.length;setBg();};
$('b_home').onclick=()=>{th=home.th;ph=home.ph;dist=home.dist;tgt.set(0,0,0);};
$('b_shot').onclick=()=>{try{ren.render(scene,cam);const a=document.createElement('a');a.href=el.toDataURL('image/png');a.download=(S.title||'model').replace(/[^a-z0-9]+/gi,'_')+'.png';a.click();}catch(x){$('info').textContent='Screenshot blocked by the browser';}};
$('b_full').onclick=()=>{try{(document.fullscreenElement?document.exitFullscreen():box.requestFullscreen());}catch(x){}};
$('ex').oninput=e=>{const k=e.target.value/100*m*.55;items.forEach(it=>it.ex.position.copy(it.dir).multiplyScalar(k));};
function resize(){ren.setSize(W(),H());cam.aspect=W()/H();cam.updateProjectionMatrix();}
window.addEventListener('resize',resize);document.addEventListener('fullscreenchange',()=>setTimeout(resize,150));
const clk=new THREE.Clock();let t=0;
(function loop(){requestAnimationFrame(loop);const dt=Math.min(.05,clk.getDelta());if(playing)t+=dt;if(auto)th+=.006;
 if(playing)items.forEach(it=>{const a=it.p.anim;if(!a)return;const s=a.speed,A=a.amp;
  if(a.type==='spin')it.pg.children[0].rotation[a.axis]=t*s;else if(a.type==='orbit')it.orb.rotation[a.axis]=t*s;
  else if(a.type==='bob')it.pg.position.y=it.base.y+Math.sin(t*s)*A*.2;else if(a.type==='pulse')it.pg.scale.setScalar(1+Math.sin(t*s*2)*A*.15);
  else if(a.type==='swing')it.pg.rotation[a.axis]=it.rot0[a.axis]+Math.sin(t*s)*A*.5;});
 place();ren.render(scene,cam);})();
}catch(err){box.innerHTML='<div style="color:#fff;padding:20px;font:14px sans-serif">3D viewer error: '+String(err.message||err)+'</div>';}
})();
</script>'''


def render_viewer(scene, height=420, accent="#ff9a1f"):
    title = re.sub(r"[<>\"'&]", "", scene.get("title", "3D model"))
    components.html(_VIEWER.replace("__SCENE__", js(scene)).replace("__H__", str(int(height))).replace("__ACC__", accent)
                    .replace("__TITLE__", title), height=int(height) + 6)


# ----------------------------------------------------------------- page
def _export_buttons(it, key):
    sc, base = it["scene"], re.sub(r"[^A-Za-z0-9]+", "_", it["scene"].get("title", "model")).strip("_") or "model"
    try:
        c1, c2, c3, c4 = st.columns(4)
        c1.download_button("⬇️ .glb", to_glb(sc), f"{base}.glb", "model/gltf-binary", key=f"{key}_glb", use_container_width=True,
                           help="Blender, AR, web viewers, Windows 3D Viewer")
        h = c2.number_input("Print height (mm)", 10, 400, 60, 10, key=f"{key}_h")
        c3.download_button("⬇️ .stl", to_stl(sc, h), f"{base}.stl", "model/stl", key=f"{key}_stl", use_container_width=True,
                           help="3D printing (slicer: Cura, PrusaSlicer, Bambu Studio)")
        c4.download_button("⬇️ .obj", to_obj_zip(sc), f"{base}_obj.zip", "application/zip", key=f"{key}_obj", use_container_width=True)
    except ImportError:
        st.info("Mesh export needs numpy:  pip install numpy")
    except Exception as e:
        st.warning(f"Could not build the export: {str(e)[:100]}")
    st.download_button("⬇️ Jarvis scene (.json)", json.dumps(sc, indent=1).encode(), it["file"], "application/json", key=f"{key}_json")


def render_models_page(user, client=None, model=None):
    items = list_scenes(user)
    st.caption(f"{len(items)} saved 3D model(s) · saved in `jarvis_data/models3d/` (included in Cloud sync) · "
               "or in chat: *generate a 3D model of a robot dog*")
    import library3d_utils
    t_sk, t_new, t_my, t_extra = st.tabs(["🌐 3D Library", "🛠️ Build with AI", f"🧊 My built models ({len(items)})", "📥 Import / backup"])
    with t_sk:
        library3d_utils.render_library_tab(user, client, model)

    with t_new:
        if client is not None and model:
            with st.form("m3d_gen"):
                prompt = st.text_input("Describe it", placeholder="Iron Man Mark 85 · a medieval castle · a rocket with 3 engines")
                detail = st.select_slider("Detail", list(DETAIL), "Detailed")
                if st.form_submit_button("🧊 Design it", type="primary") and prompt.strip():
                    with st.spinner("Jarvis is modelling…"):
                        try:
                            save_scene(user, prompt.strip(), generate_scene(client, model, prompt.strip(), detail))
                            st.rerun()
                        except Exception as e:
                            st.error(str(e))
        else:
            st.info("Type `/3d <what to build>` in chat to design with AI. Presets below work without AI.")
        st.markdown("**Ready-made science models** (no AI needed, animated)")
        names = list(PRESETS.items())
        for row in (names[:4], names[4:]):
            for col, (label, fn) in zip(st.columns(4), row):
                if col.button(label, key=f"m3d_pre_{label}", use_container_width=True):
                    save_scene(user, "preset: " + label, fn())
                    st.rerun()

    with t_my:
        if not items:
            st.info("No 3D models yet - create one in the ✨ Create tab.")
        for it in items:
            sc = it["scene"]
            n, inst = scene_stats(sc)
            with st.expander(f"🧊 {sc.get('title', 'model')} · {it['created'][:16].replace('T', ' ')} · {n} parts ({inst} pieces)"):
                st.caption(f"Prompt: {it['prompt']}")
                render_viewer(sc, 420)
                if client is not None and model:
                    with st.form(f"m3d_ref_{it['file']}"):
                        ins = st.text_input("✏️ Refine", placeholder="make it taller · paint it red · add two antennas · add a glowing core")
                        if st.form_submit_button("Apply change") and ins.strip():
                            with st.spinner("Updating the model…"):
                                try:
                                    save_scene(user, f"{it['prompt']}  ➜  {ins.strip()}", refine_scene(client, model, sc, ins.strip()))
                                    st.rerun()
                                except Exception as e:
                                    st.error(str(e))
                if st.toggle("📦 Export (GLB · STL · OBJ · JSON)", key=f"m3d_ex_{it['file']}"):
                    _export_buttons(it, f"m3d_{it['file']}")
                if st.button("🗑 Delete", key=f"m3d_del_{it['file']}"):
                    delete_scene(user, it["file"])
                    st.rerun()

    with t_extra:
        if items:
            st.download_button("⬇️ Download ALL my models (zip of .json)", export_all_json_zip(user), "my_3d_models.zip", "application/zip", key="m3d_all")
        up = st.file_uploader("Import a Jarvis scene (.json)", type=["json"], key="m3d_up")
        if up is not None and st.button("Import this model", key="m3d_imp"):
            try:
                d = json.loads(up.getvalue().decode("utf-8"))
                save_scene(user, d.get("prompt", "imported") if isinstance(d, dict) and "scene" in d else "imported",
                           validate_scene(d.get("scene", d) if isinstance(d, dict) else {}))
                st.rerun()
            except Exception as e:
                st.error(f"Not a valid scene: {str(e)[:100]}")
