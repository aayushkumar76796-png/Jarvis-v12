"""Live web access: search, page fetch, news, weather (stdlib only). Several providers with automatic fallback, so one blocked
service never means 'Jarvis answers from his 2024 memory'.  Optional keys (Streamlit Secrets / Control Panel): TAVILY_API_KEY, BRAVE_API_KEY."""
import html
import ipaddress
import json
import os
import re
import socket
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

UA = {"User-Agent": "Mozilla/5.0 (Jarvis assistant)"}
BROWSER = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
           "Accept-Language": "en-IN,en;q=0.9", "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}
LIVE_KEYWORDS = ("news", "latest", "today", "tonight", "score", "current", "search", "price", "who won", "release date", "stock", "trending",
                 "update on", "look up", "google", "recent", "announced", "results", "notification", "sample paper", "syllabus change",
                 "exam date", "date sheet", "admit card", "cutoff", "cut off", "this year", "this week", "this month", "right now", "new rule",
                 "launched", "weather", "forecast", "temperature", "who is the", "when is", "how much is", "ranking", "headline", "happening",
                 "going on", "breaking", "live", "yesterday", "tomorrow", "election", "ipl", "match", "cricket", "box office", "exchange rate",
                 "petrol", "gold rate", "sensex", "nifty", "ceo of", "prime minister", "president", "released", "launch", "version", "new ")
_YEAR = re.compile(r"\b20(2[4-9]|3\d)\b")
_LIVE_RE = re.compile(r"(what('?s| is| are) (happening|going on|new)|any (news|update)|tell me about (the )?(latest|recent|current)|"
                      r"who is (the )?(current|new)|(is|are) .{2,40} (still|now)\b)", re.I)
URL_RE = re.compile(r"https?://[^\s<>\"')]+")


def needs_live_data(text):
    low = (text or "").lower()
    return any(k in low for k in LIVE_KEYWORDS) or bool(_YEAR.search(low)) or bool(_LIVE_RE.search(low))


def should_search(text, mode="Smart"):
    """Off = never, Smart = anything time-sensitive / factual-looking, Always = every real question."""
    if mode == "Off" or not text or text.startswith("/"):
        return False
    if mode == "Always":
        return len(text.split()) >= 3
    return needs_live_data(text)


def extract_urls(text):
    return URL_RE.findall(text or "")[:2]


def _get(url, timeout=6, limit=600_000):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        ctype = r.headers.get("Content-Type", "")
        return r.read(limit).decode("utf-8", errors="ignore"), ctype


_CACHE, STATUS = {}, {}


def _cache_get(key, ttl):
    hit = _CACHE.get(key)
    return hit[1] if hit and time.time() - hit[0] < ttl else None


def _cache_put(key, val):
    if len(_CACHE) > 300:
        _CACHE.clear()
    _CACHE[key] = (time.time(), val)


def _note(name, ok, msg=""):
    STATUS[name] = {"ok": ok, "msg": str(msg)[:90], "at": time.time()}


def _strip(t):
    return html.unescape(re.sub(r"<[^>]+>", "", t or "")).strip()


def _http(url, headers=None, data=None, timeout=8, limit=900_000):
    req = urllib.request.Request(url, headers=headers or BROWSER, data=data)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(limit).decode("utf-8", errors="ignore")


def _age(dt):
    if not dt:
        return ""
    secs = max(0, (datetime.now(timezone.utc) - dt).total_seconds())
    return "just now" if secs < 90 else f"{int(secs // 60)} min ago" if secs < 5400 else f"{int(secs // 3600)} h ago" if secs < 172800 else f"{int(secs // 86400)} days ago"


def _tavily(q, n, recent):
    key = os.environ.get("TAVILY_API_KEY")
    if not key:
        return []
    body = json.dumps({"query": q, "max_results": n, "topic": "news" if recent else "general", "days": 7, "search_depth": "basic"}).encode()
    d = json.loads(_http("https://api.tavily.com/search", {"Content-Type": "application/json", "Authorization": "Bearer " + key}, body, 10))
    return [{"title": r.get("title", ""), "url": r.get("url", ""), "snippet": (r.get("content") or "")[:300]} for r in d.get("results", [])]


def _brave(q, n, recent):
    key = os.environ.get("BRAVE_API_KEY")
    if not key:
        return []
    url = "https://api.search.brave.com/res/v1/web/search?count=%d&q=%s%s" % (n, urllib.parse.quote(q), "&freshness=pm" if recent else "")
    d = json.loads(_http(url, {"X-Subscription-Token": key, "Accept": "application/json"}, None, 8))
    return [{"title": r.get("title", ""), "url": r.get("url", ""), "snippet": _strip(r.get("description", ""))} for r in d.get("web", {}).get("results", [])]


def _href(attrs):
    m = re.search(r"""href=["']([^"']+)["']""", attrs)
    href = html.unescape(m.group(1)) if m else ""
    if "uddg=" in href:
        href = urllib.parse.unquote(href.split("uddg=")[1].split("&")[0])
    return "https:" + href if href.startswith("//") else href


def _ddg_html(q, n, recent):
    page = _http("https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(q) + ("&df=m" if recent else ""))
    titles = re.findall(r"""<a([^>]*class=["'][^"']*result__a[^"']*["'][^>]*)>(.*?)</a>""", page, re.S)
    snips = re.findall(r"""<a[^>]*class=["'][^"']*result__snippet[^"']*["'][^>]*>(.*?)</a>""", page, re.S)
    return [{"title": _strip(t), "url": _href(attrs), "snippet": _strip(snips[k]) if k < len(snips) else ""} for k, (attrs, t) in enumerate(titles)]


def _ddg_lite(q, n, recent):
    page = _http("https://lite.duckduckgo.com/lite/", data=urllib.parse.urlencode({"q": q, "df": "m" if recent else ""}).encode())
    links = re.findall(r"""<a([^>]*class=["']result-link["'][^>]*)>(.*?)</a>""", page, re.S)
    snips = re.findall(r"""<td[^>]*class=["']result-snippet["'][^>]*>(.*?)</td>""", page, re.S)
    return [{"title": _strip(t), "url": _href(attrs), "snippet": _strip(snips[k]) if k < len(snips) else ""} for k, (attrs, t) in enumerate(links)]


def _bing(q, n, recent):
    page = _http("https://www.bing.com/search?setlang=en-IN&cc=IN&q=" + urllib.parse.quote(q) + ("&filters=ex1%3a%22ez3%22" if recent else ""))
    out = []
    for blk in re.findall(r'<li class="b_algo".*?</li>', page, re.S):
        m = re.search(r'<h2[^>]*><a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', blk, re.S)
        if m:
            p = re.search(r"<p[^>]*>(.*?)</p>", blk, re.S)
            out.append({"title": _strip(m.group(2)), "url": html.unescape(m.group(1)), "snippet": _strip(p.group(1)) if p else ""})
    return out


def _news_as_search(q, n, recent):
    return [{"title": i["title"], "url": i["url"], "snippet": f"News · {i.get('age') or i['date'][:16]}"} for i in get_news(q, n)] if recent else []


def search_web(query, max_results=4, recent=None):
    """Web search -> list of {title, url, snippet}. Tries Tavily, Brave (if you added a key), DuckDuckGo, DuckDuckGo Lite, Bing, then news."""
    q = (query or "").strip()
    if not q:
        return []
    recent = needs_live_data(q) if recent is None else recent
    key = ("s", q.lower(), max_results, recent)
    hit = _cache_get(key, 120)
    if hit is not None:
        return hit
    for name, fn in (("Tavily", _tavily), ("Brave", _brave), ("DuckDuckGo", _ddg_html), ("DuckDuckGo Lite", _ddg_lite), ("Bing", _bing), ("Google News", _news_as_search)):
        try:
            res = [r for r in fn(q, max_results, recent) if r.get("url") and r.get("title")][:max_results]
        except Exception as e:
            _note(name, False, e)
            continue
        if res:
            _note(name, True, f"{len(res)} results")
            _cache_put(key, res)
            return res
        _note(name, False, "no results (blocked or empty)")
    return []


def format_search_results(results):
    if not results:
        return "No live search results available."
    return "\n".join(f"- {r['title']} ({r['url']}): {r['snippet']}" for r in results)


def _is_public_host(host):
    try:
        for info in socket.getaddrinfo(host, None):
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                return False
        return True
    except Exception:
        return False


def fetch_page_text(url, max_chars=5000):
    """Readable text of a public web page. Blocks localhost/private networks."""
    p = urllib.parse.urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname or not _is_public_host(p.hostname):
        return "Blocked: only public http(s) pages can be fetched."
    try:
        page, ctype = _get(url, timeout=8)
    except Exception as e:
        return f"Could not fetch page: {e}"
    if "html" not in ctype and "text" not in ctype:
        return f"Unsupported content type: {ctype}"
    page = re.sub(r"(?is)<(script|style|noscript|svg|header|footer|nav)[^>]*>.*?</\1>", " ", page)
    title = re.search(r"(?is)<title[^>]*>(.*?)</title>", page)
    text = html.unescape(re.sub(r"<[^>]+>", " ", page))
    text = re.sub(r"\s+", " ", text).strip()
    head = f"Title: {html.unescape(title.group(1)).strip()}\n" if title else ""
    return head + text[:max_chars]


def _rss(xml, count):
    out = []
    for i in ET.fromstring(xml).findall(".//item"):
        try:
            dt = parsedate_to_datetime(i.findtext("pubDate", ""))
            dt = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except Exception:
            dt = None
        out.append({"title": _strip(i.findtext("title", "")), "url": i.findtext("link", ""), "date": i.findtext("pubDate", ""), "age": _age(dt), "_dt": dt})
    out.sort(key=lambda x: x["_dt"] or datetime(1970, 1, 1, tzinfo=timezone.utc), reverse=True)     # newest first
    for o in out:
        o.pop("_dt")
    return out[:count]


def get_news(topic="", count=5):
    """Fresh headlines, newest first (age shown). Google News -> Bing News -> Tavily."""
    key = ("n", (topic or "").lower(), count)
    hit = _cache_get(key, 180)
    if hit is not None:
        return hit
    q = urllib.parse.quote((topic + " when:3d") if topic else "")
    sources = [("Google News", (f"https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en" if topic else "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en")),
               ("Bing News", f"https://www.bing.com/news/search?q={urllib.parse.quote(topic or 'India top news')}&format=RSS&setmkt=en-IN")]
    for name, url in sources:
        try:
            items = _rss(_http(url, UA, None, 8), count)
        except Exception as e:
            _note(name, False, e)
            continue
        if items:
            _note(name, True, f"{len(items)} headlines")
            _cache_put(key, items)
            return items
        _note(name, False, "no headlines")
    try:
        items = [{"title": r["title"], "url": r["url"], "date": "", "age": ""} for r in _tavily(topic or "top news India today", count, True)]
        if items:
            _note("Tavily News", True, f"{len(items)} headlines")
            return items
    except Exception as e:
        _note("Tavily News", False, e)
    return []


def format_news(items):
    return "\n".join(f"- {n['title']} ({n.get('age') or n['date'][:16]})" for n in items) or "No headlines available."


_WMO = {0: ("☀️", "Clear"), 1: ("🌤️", "Mostly clear"), 2: ("⛅", "Partly cloudy"), 3: ("☁️", "Overcast"),
        45: ("🌫️", "Fog"), 48: ("🌫️", "Fog"), 51: ("🌦️", "Light drizzle"), 53: ("🌦️", "Drizzle"), 55: ("🌧️", "Heavy drizzle"),
        61: ("🌧️", "Light rain"), 63: ("🌧️", "Rain"), 65: ("🌧️", "Heavy rain"), 71: ("🌨️", "Snow"), 80: ("🌦️", "Showers"),
        81: ("🌧️", "Showers"), 82: ("⛈️", "Violent showers"), 95: ("⛈️", "Thunderstorm"), 96: ("⛈️", "Thunderstorm"), 99: ("⛈️", "Thunderstorm")}


def _wmo(code):
    return _WMO.get(code, ("🌡️", "Unknown"))


def _desc_icon(d):
    d = d.lower()
    for words, ico in ((("thunder",), "⛈️"), (("snow", "sleet", "ice"), "🌨️"), (("rain", "drizzle", "shower"), "🌧️"), (("fog", "mist", "haze"), "🌫️"),
                       (("overcast",), "☁️"), (("cloud",), "⛅"), (("clear", "sunny"), "☀️")):
        if any(w in d for w in words):
            return ico
    return "🌡️"


def _weather_openmeteo(city):
    geo = json.loads(_http("https://geocoding-api.open-meteo.com/v1/search?count=1&name=" + urllib.parse.quote(city), UA, None, 7))
    g = geo["results"][0]
    url = ("https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s&timezone=auto&forecast_days=4"
           "&current=temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code"
           "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max") % (g["latitude"], g["longitude"])
    d = json.loads(_http(url, UA, None, 7))
    c, dl = d["current"], d["daily"]
    ico, desc = _wmo(c["weather_code"])
    days = []
    for i in range(1, 4):
        di, _ = _wmo(dl["weather_code"][i])
        days.append({"day": datetime.fromisoformat(dl["time"][i]).strftime("%a"), "icon": di, "hi": round(dl["temperature_2m_max"][i]),
                     "lo": round(dl["temperature_2m_min"][i]), "rain": dl["precipitation_probability_max"][i]})
    return {"ok": True, "city": g["name"], "icon": ico, "desc": desc, "temp": round(c["temperature_2m"]), "feels": round(c["apparent_temperature"]),
            "humidity": c["relative_humidity_2m"], "wind": round(c["wind_speed_10m"]), "days": days, "short": f"{ico} {round(c['temperature_2m'])}°C {desc}"}


def _weather_wttr(city):
    d = json.loads(_http("https://wttr.in/" + urllib.parse.quote(city) + "?format=j1", UA, None, 9))
    c = d["current_condition"][0]
    desc = c["weatherDesc"][0]["value"]
    ico = _desc_icon(desc)
    days = []
    for w in d["weather"][1:4]:
        dd = w["hourly"][4]["weatherDesc"][0]["value"] if len(w.get("hourly", [])) > 4 else desc
        days.append({"day": datetime.strptime(w["date"], "%Y-%m-%d").strftime("%a"), "icon": _desc_icon(dd), "hi": int(w["maxtempC"]), "lo": int(w["mintempC"]),
                     "rain": max(int(h.get("chanceofrain", 0)) for h in w["hourly"])})
    return {"ok": True, "city": city, "icon": ico, "desc": desc, "temp": int(c["temp_C"]), "feels": int(c["FeelsLikeC"]), "humidity": int(c["humidity"]),
            "wind": int(c["windspeedKmph"]), "days": days, "short": f"{ico} {c['temp_C']}°C {desc}"}


def get_weather_data(city="Bengaluru"):
    """Open-Meteo first, wttr.in as backup. Good answers are cached 10 min; failures are retried after 1 min."""
    key = ("w", city.lower())
    hit = _cache_get(key, 600)
    if hit is not None:
        return hit
    if _cache_get(key + ("fail",), 60):
        return {"ok": False, "city": city, "short": "Weather offline"}
    for name, fn in (("Open-Meteo", _weather_openmeteo), ("wttr.in", _weather_wttr)):
        try:
            res = fn(city)
            _note(name, True, "ok")
            _cache_put(key, res)
            return res
        except Exception as e:
            _note(name, False, e)
    _cache_put(key + ("fail",), True)
    return {"ok": False, "city": city, "short": "Weather offline"}


def web_status(run=True):
    """Live check of every provider -> [(name, ok, ms, note)]. Used by Security -> Internet check."""
    tests = [("Google News", lambda: bool(_rss(_http("https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en", UA, None, 8), 3))),
             ("Bing News", lambda: bool(_rss(_http("https://www.bing.com/news/search?q=India&format=RSS", UA, None, 8), 3))),
             ("DuckDuckGo", lambda: bool(_ddg_html("python language", 3, False))), ("DuckDuckGo Lite", lambda: bool(_ddg_lite("python language", 3, False))),
             ("Bing", lambda: bool(_bing("python language", 3, False))), ("Open-Meteo", lambda: _weather_openmeteo("Bengaluru")["ok"]),
             ("wttr.in", lambda: _weather_wttr("Bengaluru")["ok"])]
    if os.environ.get("TAVILY_API_KEY"):
        tests.insert(0, ("Tavily", lambda: bool(_tavily("today news India", 3, True))))
    if os.environ.get("BRAVE_API_KEY"):
        tests.insert(0, ("Brave", lambda: bool(_brave("today news India", 3, True))))
    out = []
    for name, fn in tests:
        t0 = time.time()
        try:
            ok, note = bool(fn()), ""
        except Exception as e:
            ok, note = False, str(e)[:80]
        out.append((name, ok, int((time.time() - t0) * 1000), note or ("works" if ok else "returned nothing")))
    return out


def get_weather(city="Bengaluru"):
    return get_weather_data(city)["short"]
