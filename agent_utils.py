"""Jarvis agent: decides whether a question needs live tools, picks them, runs them, returns context for the answer.
(Stand-in written to match Jarvis.py's calls - replace with your original if you find it.)

wants_agent(text, mode)                       -> bool            mode = settings 'agent_mode': Auto / Always / Off
gather(client, model, user, text, city, on_step) -> (context_text, sources[{title,url}], steps[(tool, arg, short_output)])
"""
import json
import re

from web_tools import fetch_page_text, format_news, get_news, get_weather_data, search_web, extract_urls

_LIVE = re.compile(r"\b(latest|today|tonight|tomorrow|current(ly)?|right now|news|headlines?|price of|stock|score|who won|weather|forecast|temperature|"
                   r"trending|release date|search( for)?|look up|find out|compare|vs\.?|update on|how much is|exchange rate)\b", re.I)
TOOLS = ("search", "news", "weather", "fetch")


def wants_agent(text, mode="Auto"):
    mode = (mode or "Auto").lower()
    if mode == "off" or not text or text.strip().startswith("/"):
        return False
    if mode == "always":
        return len(text.split()) >= 3
    return bool(_LIVE.search(text) or extract_urls(text))


def _heuristic_plan(text, city):
    low, plan = text.lower(), []
    for u in extract_urls(text)[:1]:
        plan.append(("fetch", u))
    if re.search(r"weather|forecast|temperature|rain", low):
        plan.append(("weather", city))
    if re.search(r"news|headline", low):
        plan.append(("news", re.sub(r"(?i)\b(latest|news|headlines?|about|on|the|today)\b", "", text).strip()))
    if not plan or re.search(r"search|look up|compare|price|who|when|how much|score|release", low):
        plan.append(("search", text))
    return plan[:3]


def _plan(client, model, text, city):
    prompt = ('Pick up to 3 tools to answer the question. Tools: search(query), news(topic), weather(city), fetch(url). '
              'Reply ONLY JSON: {"tools":[{"tool":"search","arg":"short query"}]}')
    try:
        r = client.chat.completions.create(model=model, temperature=0, max_tokens=200, response_format={"type": "json_object"},
                                           messages=[{"role": "system", "content": prompt}, {"role": "user", "content": text}])
        data = json.loads(r.choices[0].message.content or "{}")
        plan = [(t["tool"], str(t.get("arg", ""))[:200]) for t in data.get("tools", []) if t.get("tool") in TOOLS][:3]
        return plan or _heuristic_plan(text, city)
    except Exception:
        return _heuristic_plan(text, city)


def gather(client, model, user, text, city="Bengaluru", on_step=None):
    ctx, sources, steps = "", [], []
    for tool, arg in _plan(client, model, text, city):
        if on_step:
            try:
                on_step(f"{tool}", arg)
            except Exception:
                pass
        try:
            if tool == "search":
                res = search_web(arg or text, 5)
                out = "\n".join(f"- {r['title']}: {r['snippet']} ({r['url']})" for r in res) or "no results"
                sources += [{"title": r["title"], "url": r["url"]} for r in res]
            elif tool == "news":
                items = get_news(arg, 5)
                out = format_news(items) or "no headlines"
                sources += [{"title": i["title"], "url": i["url"]} for i in items if i.get("url")]
            elif tool == "weather":
                w = get_weather_data(arg or city)
                out = w.get("short", "") if isinstance(w, dict) else str(w)
            else:
                out = fetch_page_text(arg)
                sources.append({"title": arg[:60], "url": arg})
        except Exception as e:
            out = f"tool failed: {str(e)[:80]}"
        steps.append((tool, arg, out[:200]))
        ctx += f"[Tool: {tool} '{arg[:60]}']\n{out[:3500]}\n\n"
    return ctx, sources, steps
