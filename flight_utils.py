"""✈️ Flight finder: "find flights from Delhi to Tokyo next Friday" -> understands cities + date and opens live Google Flights results.
Jarvis cannot see live fares itself (that needs a paid airline API) - he builds the exact search links and tells you what he understood."""
import re
import urllib.parse
from datetime import date, datetime, timedelta

_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}


def parse_date(text, today=None):
    today = today or date.today()
    low = (text or "").lower()
    m = re.search(r"\b(20\d\d)-(\d\d)-(\d\d)\b", low)
    if m:
        return date(int(m[1]), int(m[2]), int(m[3]))
    if "day after tomorrow" in low:
        return today + timedelta(days=2)
    if "tomorrow" in low:
        return today + timedelta(days=1)
    if re.search(r"\btoday\b", low):
        return today
    m = re.search(r"\bin (\d{1,2}) days?\b", low)
    if m:
        return today + timedelta(days=int(m[1]))
    m = re.search(r"\b(?:next|this|coming)?\s*(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", low)
    if m:                                       # the upcoming such weekday (never today)
        return today + timedelta(days=(_DAYS.index(m[1]) - today.weekday()) % 7 or 7)
    m = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*(?:\s+(20\d\d))?\b", low) or \
        re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(20\d\d))?\b", low)
    if m:
        a, b, y = m.group(1), m.group(2), m.group(3)
        day, mon = (int(a), _MONTHS[b[:3]]) if a.isdigit() else (int(b), _MONTHS[a[:3]])
        year = int(y) if y else today.year
        d = date(year, mon, day)
        return d if (y or d >= today) else date(year + 1, mon, day)
    return None


def parse_trip(text):
    """-> (origin, destination, date|None, return_date|None). Origin may be ''."""
    t = re.sub(r"(?i)\b(please|jarvis|find|search|show|get|me|book|look up|cheap|cheapest|best|the|a|some|any|one way|round trip|flights?|flight|fly|ticket|tickets|for)\b", " ", text)
    o = d = ""
    end = r"(?=\s+(?:on|next|this|coming|tomorrow|today|in|at|for|return|and|by|\d)|$|[,.!?])"
    m = re.search(r"(?i)\bfrom\s+([A-Za-z .'-]{2,30}?)\s+to\s+([A-Za-z .'-]{2,30}?)" + end, t + " ")
    if m:
        o, d = m.group(1), m.group(2)
    else:
        m = re.match(r"(?i)\s*([A-Za-z][A-Za-z .'-]{1,29}?)\s+to\s+([A-Za-z .'-]{2,30}?)" + end, t + " ")
        if m:
            o, d = m.group(1), m.group(2)
        else:
            m = re.search(r"(?i)\bto\s+([A-Za-z .'-]{2,30}?)(?:\s+from\s+([A-Za-z .'-]{2,30}?))?" + end, t + " ")
            if m:
                d, o = m.group(1), m.group(2) or ""
    clean = lambda s: re.sub(r"\s+", " ", s).strip(" .,-").title()
    low = text.lower()
    ret = None
    r = re.search(r"(?:return(?:ing)?|back)(?:\s+on)?\s+(.+)$", low)
    if r:
        ret = parse_date(r.group(1))
    main = low.split("return")[0].split(" back ")[0]
    return clean(o), clean(d), parse_date(main), ret


def build(text):
    """-> dict(ok, reply) with ready links."""
    o, d, dep, ret = parse_trip(text)
    if not d:
        return {"ok": False, "reply": "Tell me where to: e.g. *flights from Delhi to Tokyo next Friday*."}
    q = f"Flights from {o} to {d}" if o else f"Flights to {d}"
    if dep:
        q += f" on {dep.isoformat()}"
    if ret:
        q += f" returning {ret.isoformat()}"
    g = "https://www.google.com/travel/flights?q=" + urllib.parse.quote(q)
    web = "https://www.google.com/search?q=" + urllib.parse.quote(q + " cheapest")
    seen = f"**{o or 'your city'} → {d}**" + (f" · leaving **{dep:%a %d %b %Y}**" if dep else " · date flexible") + (f" · back **{ret:%a %d %b %Y}**" if ret else "")
    return {"ok": True, "origin": o, "dest": d, "date": dep, "return": ret, "google": g, "web": web,
            "reply": f"✈️ {seen}\n\n[🔎 Open live prices on Google Flights]({g}) · [All airlines & deals]({web})\n\n"
                     "I can't read live fares myself, but those links open the exact search. " + ("" if o else "Tell me your departure city and I'll refine it.")}
