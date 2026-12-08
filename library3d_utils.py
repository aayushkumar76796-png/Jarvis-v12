"""🌐 Jarvis 3D Library - "3d model of iron man" finds the most viewed / most liked real model, shows it, links it,
lets you download it and keeps it in your library.  Searching needs no key. Downloading needs your free 3D library token saved as
MODEL3D_API_TOKEN (Control Panel → API Keys; the setup guide says where to get it). Models stay credited to their authors with the licence link.
Library: jarvis_data/library3d/<User>/library.json (cloud backup + JSON vault); downloaded files stay on the server in library3d_files/."""
import json
import math
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

import streamlit as st
import streamlit.components.v1 as components

from data_paths import path as _dp

API = "https://api.sketchfab.com/v3"
UID_RE = re.compile(r"^[0-9a-f]{32}$")
UA = {"User-Agent": "Mozilla/5.0 (Jarvis assistant)", "Accept": "application/json"}
SORT_KEY = {"views": "-viewCount", "likes": "-likeCount"}
STOP = set("please jarvis show me get find search open download give a an the 3d model models of for from sketchfab most viewed liked popular best top link "
           "and with i want need can you create make build generate your my some real good famous".split())
MAX_DOWNLOAD = 200 * 1024 * 1024
OK_HOSTS = (".sketchfab.com", ".sketchfab.net", ".amazonaws.com", ".cloudfront.net")


def _safe(user):
    return "".join(c for c in user if c.isalnum() or c in "_-") or "user"


def _clean(t, n=90):
    return re.sub(r"[\[\]()<>`*_|]", "", str(t or "")).strip()[:n]


def token():
    return os.environ.get("MODEL3D_API_TOKEN", "").strip() or os.environ.get("SKETCHFAB_API_TOKEN", "").strip()


def _api(path, params=None, tok="", timeout=12):
    url = API + path + (("?" + urllib.parse.urlencode(params)) if params else "")
    headers = dict(UA)
    if tok:
        headers["Authorization"] = "Token " + tok
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as r:
        return json.loads(r.read(3_000_000).decode("utf-8", errors="ignore"))


# ----------------------------------------------------------------- understanding the request
def interpret(client, model, text):
    """-> (search words, 'views' | 'likes'). Fixes spelling with the AI (if available); always has a plain fallback."""
    low = (text or "").lower()
    sort = "likes" if re.search(r"\b(liked|likes|popular|favou?rite|loved|best)\b", low) else "views"
    plain = " ".join(w for w in re.findall(r"[A-Za-z0-9'\-+.]+", text or "") if w.lower() not in STOP).strip() or (text or "").strip()
    if client is not None and model and plain:
        try:
            r = client.chat.completions.create(model=model, temperature=0, max_tokens=80, response_format={"type": "json_object"}, messages=[
                {"role": "system", "content": 'The user wants a 3D model. Fix any spelling mistakes and return the best short English search words '
                                              '(max 6 words, no filler). Reply ONLY JSON: {"query":"...","sort":"views" or "likes"}. sort=likes only if they asked for '
                                              'most liked / popular / best, otherwise views.'},
                {"role": "user", "content": text}])
            d = json.loads(r.choices[0].message.content or "{}")
            q = _clean(d.get("query"), 80)
            if q:
                return q, ("likes" if d.get("sort") == "likes" else sort)
        except Exception:
            pass
    return plain[:80], sort


# ----------------------------------------------------------------- searching
def _norm(r):
    thumbs = (r.get("thumbnails") or {}).get("images") or []
    thumb = ""
    if thumbs:
        thumb = min(thumbs, key=lambda i: abs((i.get("width") or 0) - 640)).get("url", "")
    user = r.get("user") or {}
    lic = r.get("license") or {}
    uid = r.get("uid", "")
    return {"uid": uid, "name": _clean(r.get("name")), "author": _clean(user.get("displayName") or user.get("username"), 60),
            "author_url": user.get("profileUrl", ""), "views": int(r.get("viewCount") or 0), "likes": int(r.get("likeCount") or 0),
            "faces": int(r.get("faceCount") or 0), "downloadable": bool(r.get("isDownloadable")),
            "license": _clean(lic.get("label") or lic.get("fullName") or lic.get("slug") or "", 60), "license_url": lic.get("url", ""),
            "tags": [t.get("name", "").lower() for t in (r.get("tags") or []) if isinstance(t, dict)][:15],
            "thumb": thumb, "url": r.get("viewerUrl") or f"https://sketchfab.com/3d-models/{uid}"}


def _tokens(q):
    return [w for w in re.findall(r"[a-z0-9]+", q.lower()) if len(w) >= 2 and w not in STOP]


def rank(items, query, sort):
    """Keeps models that really match the words, then orders them by the metric you asked for (views or likes)."""
    toks = _tokens(query)
    metric = "likes" if sort == "likes" else "views"

    def rel(i):
        hay = i["name"].lower() + " " + " ".join(i["tags"])
        return sum(1 for t in toks if t in hay)
    need = max(1, math.ceil(len(toks) / 2)) if toks else 0
    good = [i for i in items if rel(i) >= need] or items
    return sorted(good, key=lambda i: (rel(i) >= len(toks), i[metric]), reverse=True)


def search(query, sort="views", count=24, downloadable=False):
    """-> list of models (best first). Raises on network errors so the caller can fall back."""
    base = {"type": "models", "q": query, "count": count}
    if downloadable:
        base["downloadable"] = "true"
    seen, items = set(), []
    for extra in ({}, {"sort_by": SORT_KEY.get(sort, "-viewCount")}):        # best text matches AND the top by views/likes
        try:
            for r in _api("/search", {**base, **extra}).get("results", []):
                if UID_RE.match(r.get("uid", "")) and r["uid"] not in seen:
                    seen.add(r["uid"])
                    items.append(_norm(r))
        except urllib.error.URLError:
            if not items:
                raise
    return rank(items, query, sort)


def model_info(uid):
    """Full details of one model (licence, author, counts)."""
    return _norm(_api(f"/models/{uid}"))


# ----------------------------------------------------------------- library (metadata saved forever; files kept on the server)
def _lib_path(user):
    return _dp("library3d", _safe(user), "library.json")


def list_library(user):
    try:
        with open(_lib_path(user), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def _write_lib(user, rows):
    with open(_lib_path(user), "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=1, ensure_ascii=False, sort_keys=True)


def save_to_library(user, item, query="", sort=""):
    rows = [r for r in list_library(user) if r.get("uid") != item["uid"]]
    old = next((r for r in list_library(user) if r.get("uid") == item["uid"]), {})
    rows.insert(0, {**{k: item[k] for k in ("uid", "name", "author", "author_url", "views", "likes", "faces", "downloadable", "license", "license_url", "thumb", "url")},
                    "query": query or old.get("query", ""), "sort": sort or old.get("sort", ""), "saved": old.get("saved") or datetime.now().isoformat(timespec="seconds"),
                    "file": old.get("file", ""), "format": old.get("format", ""), "size": old.get("size", 0)})
    _write_lib(user, rows)


def remove_from_library(user, uid):
    rows = list_library(user)
    for r in rows:
        if r.get("uid") == uid and r.get("file"):
            try:
                os.remove(_file_path(user, r["file"]))
            except OSError:
                pass
    _write_lib(user, [r for r in rows if r.get("uid") != uid])


def _file_path(user, name):
    return _dp("library3d_files", _safe(user), os.path.basename(name))


# ----------------------------------------------------------------- download (needs MODEL3D_API_TOKEN)
def download(user, uid, tok=""):
    """-> (ok, message). Saves the file on the server and records it in the library."""
    tok = tok or token()
    if not UID_RE.match(uid):
        return False, "Bad model id."
    if not tok:
        return False, "Add your free 3D library token first (Control Panel → API Keys → MODEL3D_API_TOKEN)."
    try:
        d = _api(f"/models/{uid}/download", tok=tok)
    except urllib.error.HTTPError as e:
        return False, {401: "Your 3D library token was rejected - copy it again from the 3D site's account settings (Password & API).",
                       403: "The author has not allowed downloads for this model (or you must accept its licence on the original page first). Use the link to open it there.",
                       404: "Model not found."}.get(e.code, f"The 3D library said error {e.code}.")
    except Exception as e:
        return False, f"Could not reach the 3D library: {str(e)[:80]}"
    for fmt in ("glb", "gltf", "usdz", "source"):
        info = d.get(fmt)
        if isinstance(info, dict) and str(info.get("url", "")).startswith("https://"):
            break
    else:
        return False, "No downloadable file is offered for this model."
    host = urllib.parse.urlparse(info["url"]).hostname or ""
    if not host.endswith(OK_HOSTS):
        return False, "Download blocked: unexpected file host."
    if int(info.get("size") or 0) > MAX_DOWNLOAD:
        return False, f"File is {int(info['size']) // 1048576} MB - too big to fetch here. Download it from the original page directly."
    ext = {"glb": "glb", "gltf": "zip", "usdz": "usdz", "source": "zip"}[fmt]
    target = _file_path(user, f"{uid}.{ext}")
    try:
        with urllib.request.urlopen(urllib.request.Request(info["url"], headers={"User-Agent": UA["User-Agent"]}), timeout=60) as r, open(target + ".part", "wb") as f:
            got = 0
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                got += len(chunk)
                if got > MAX_DOWNLOAD:
                    raise OSError("file too large")
                f.write(chunk)
        os.replace(target + ".part", target)
    except Exception as e:
        try:
            os.remove(target + ".part")
        except OSError:
            pass
        return False, f"Download failed: {str(e)[:80]}"
    rows = list_library(user)
    for r in rows:
        if r.get("uid") == uid:
            r.update(file=os.path.basename(target), format=fmt, size=os.path.getsize(target))
    _write_lib(user, rows)
    return True, f"Downloaded {fmt.upper()} ({os.path.getsize(target) // 1024} KB) and saved in your library."


# ----------------------------------------------------------------- chat helper
def find_for_chat(client, model, user, text):
    """For "3d model of X": -> {'best','alts','query','sort'} (best is saved in your library) or None when the 3D library can't be reached / has nothing."""
    q, sort = interpret(client, model, text)
    try:
        items = search(q, sort, 24)
    except Exception:
        return None
    if not items:
        return None
    best = items[0]
    try:
        best = {**best, **{k: v for k, v in model_info(best["uid"]).items() if v and k in ("license", "license_url", "author", "author_url", "downloadable")}}
    except Exception:
        pass
    save_to_library(user, best, q, sort)
    return {"best": best, "alts": items[1:5], "query": q, "sort": sort}


def summary_line(hit):
    b, how = hit["best"], "most viewed" if hit["sort"] == "views" else "most liked"
    lic = f" · {b['license']}" if b.get("license") else ""
    return (f"🌐 **{b['name']}** - model by **{b['author']}** · {how} match for “{hit['query']}” · 👁 {b['views']:,} · ❤️ {b['likes']:,}{lic}\n\n"
            f"[🔗 Open original model page]({b['url']}) · saved to your library (Gallery → 3D models → 🌐 3D Library, where you can download it).")


# ----------------------------------------------------------------- display
def render_embed(uid, height=420):
    if not UID_RE.match(uid or ""):
        return
    components.html(f'<iframe title="3D model" src="https://sketchfab.com/models/{uid}/embed?autostart=1&ui_theme=dark&dnt=1&ui_infos=0" '
                    f'style="width:100%;height:{int(height)}px;border:0;border-radius:14px;background:#000" allow="autoplay; fullscreen; xr-spatial-tracking" '
                    f'allowfullscreen mozallowfullscreen webkitallowfullscreen></iframe>', height=int(height) + 8)


def _stats(i):
    bits = [f"👁 {i['views']:,}", f"❤️ {i['likes']:,}"]
    if i.get("faces"):
        bits.append(f"△ {i['faces']:,}")
    bits.append("⬇️ downloadable" if i.get("downloadable") else "🔒 view only")
    return " · ".join(bits)


def _credit(i):
    lic = f" · licence: [{i['license']}]({i['license_url']})" if i.get("license") and i.get("license_url") else (f" · licence: {i['license']}" if i.get("license") else "")
    return f"Model by **{i['author']}** · [original page]({i['url']}){lic}"


def _actions(user, item, key):
    """Open / Save / Download buttons for one model."""
    c1, c2, c3 = st.columns(3)
    c1.link_button("🔗 Open original page", item["url"], use_container_width=True)
    in_lib = any(r["uid"] == item["uid"] for r in list_library(user))
    if c2.button("✅ In my library" if in_lib else "💾 Save to library", key=f"sk_save_{key}", use_container_width=True, disabled=in_lib):
        save_to_library(user, item, st.session_state.get("sk_query", ""), st.session_state.get("sk_sort", ""))
        st.rerun()
    row = next((r for r in list_library(user) if r["uid"] == item["uid"]), {})
    if row.get("file") and os.path.exists(_file_path(user, row["file"])):
        with open(_file_path(user, row["file"]), "rb") as f:
            c3.download_button(f"⬇️ Download .{row['format'].upper()} ({row['size'] // 1024} KB)", f.read(), row["file"], "application/octet-stream",
                               key=f"sk_dl_{key}", use_container_width=True)
    elif c3.button("⬇️ Download", key=f"sk_get_{key}", use_container_width=True, disabled=not item.get("downloadable")):
        if not in_lib:
            save_to_library(user, item, st.session_state.get("sk_query", ""), st.session_state.get("sk_sort", ""))
        with st.spinner("Jarvis is downloading…"):
            ok, msg = download(user, item["uid"])
        (st.success if ok else st.error)(msg)
        if ok:
            st.rerun()
    if not token() and item.get("downloadable"):
        st.caption("To download: add your free 3D library token (Control Panel → API Keys → MODEL3D_API_TOKEN).")


def render_model(user, item, key, height=420):
    render_embed(item["uid"], height)
    st.markdown(_credit(item))
    st.caption(_stats(item))
    _actions(user, item, key)


def render_library_tab(user, client=None, model=None):
    st.caption("Real 3D models - Jarvis picks the most viewed or most liked match, shows it, links it and saves it.")
    if st.session_state.get("sk_selected"):          # arrived from "Download" in a chat message
        uid = st.session_state.pop("sk_selected")
        try:
            st.session_state.sk_results = [model_info(uid)]
        except Exception:
            lib = [r for r in list_library(user) if r["uid"] == uid]
            st.session_state.sk_results = lib[:1] or st.session_state.get("sk_results", [])
    with st.form("sk_form"):
        q = st.text_input("What do you want?", placeholder="iron man · ferrari · human heart · solar system  (spelling mistakes are fine)")
        c1, c2 = st.columns(2)
        sort_label = c1.selectbox("Pick the", ["Most viewed", "Most liked"])
        only_dl = c2.checkbox("Only downloadable", value=False)
        go = st.form_submit_button("🔎 Find 3D model", type="primary")
    if go and q.strip():
        with st.spinner("Jarvis is searching…"):
            try:
                words, sort = interpret(client, model, q)
                if sort_label == "Most liked":
                    sort = "likes"
                st.session_state.sk_query, st.session_state.sk_sort = words, sort
                st.session_state.sk_results = search(words, sort, 24, only_dl)
                st.session_state.sk_pick = 0
                if not st.session_state.sk_results:
                    st.warning(f"Nothing found for “{words}”. Try other words.")
            except Exception as e:
                st.error(f"Jarvis could not reach the 3D library ({str(e)[:70]}). Check your internet and try again.")
    res = st.session_state.get("sk_results") or []
    if res:
        pick = min(st.session_state.get("sk_pick", 0), len(res) - 1)
        st.markdown(f"**{st.session_state.get('sk_query', '')}** · {len(res)} model(s) · {'most liked' if st.session_state.get('sk_sort') == 'likes' else 'most viewed'} first")
        render_model(user, res[pick], f"main_{res[pick]['uid'][:8]}")
        if len(res) > 1:
            st.markdown("**More results**")
            for row in range(1, min(len(res), 10), 3):
                for col, (k, it) in zip(st.columns(3), [(k, res[k]) for k in range(row, min(row + 3, len(res)))]):
                    with col:
                        if it.get("thumb"):
                            st.image(it["thumb"], use_container_width=True)
                        st.markdown(f"**{it['name'][:40]}**")
                        st.caption(_stats(it))
                        if st.button("👁 Show this", key=f"sk_show_{it['uid'][:10]}", use_container_width=True):
                            st.session_state.sk_pick = k
                            st.rerun()
    lib = list_library(user)
    st.divider()
    st.markdown(f"#### 📚 My 3D library ({len(lib)})")
    if not lib:
        st.caption("Every model Jarvis shows you is saved here with its link, so you can come back to it any time.")
    for r in lib:
        with st.expander(f"🌐 {r['name'][:50]} · {r.get('author', '')} · saved {r.get('saved', '')[:10]}"):
            render_model(user, r, f"lib_{r['uid'][:8]}", 360)
            if st.button("🗑 Remove from library", key=f"sk_rm_{r['uid'][:10]}"):
                remove_from_library(user, r["uid"])
                st.rerun()
