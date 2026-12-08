"""🧭 Multi-step planner (planner -> executor -> error recovery -> task history).
"/plan research the best phones under 20000, compare two and tell me the weather in Pune" ->
  1) the AI writes a short plan (max 6 steps) using the tools below, 2) each step runs, a failed step is retried / swapped for a backup source,
  3) every run is saved (task queue history) and the results go to Jarvis to write the final answer.
Tools that work on a hosted server: search, news, weather, fetch, calc, recall, model3d, flights."""
import ast
import json
import operator
import re
import time
import uuid
from datetime import datetime

from data_paths import path as _dp

TOOL_HELP = {"search": "web search (query)", "news": "fresh headlines (topic)", "weather": "weather (city)", "fetch": "read a web page (url)",
             "calc": "arithmetic (expression like 2400*0.18)", "recall": "what Jarvis remembers about the user (topic)",
             "model3d": "find a 3D model (what)", "flights": "flight search links (from X to Y on date)"}
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow, ast.Mod: operator.mod,
        ast.FloorDiv: operator.floordiv, ast.USub: operator.neg, ast.UAdd: operator.pos}
_MULTI = re.compile(r"\b(and then|then|after that|afterwards|step by step plan|first .{3,60} then)\b", re.I)


def wants_plan(text):
    t = (text or "").strip()
    return t.lower().startswith(("/plan ", "/agent ")) or (len(t.split()) >= 14 and bool(_MULTI.search(t)))


def goal_of(text):
    return re.sub(r"(?i)^/(plan|agent)\s+", "", text or "").strip()


def _calc(expr):
    def ev(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and abs(b) > 12:
                raise ValueError("power too large")
            return _OPS[type(n.op)](a, b)
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.operand))
        raise ValueError("only plain arithmetic is allowed")
    return ev(ast.parse(expr.replace("×", "*").replace("÷", "/").replace("^", "**").replace(",", ""), mode="eval").body)


# ----------------------------------------------------------------- tools: each returns (text, sources)
def _t_search(arg, ctx):
    import web_tools as w
    res = w.search_web(arg, 5)
    if not res:
        raise RuntimeError("no results")
    return "\n".join(f"- {r['title']}: {r['snippet']} ({r['url']})" for r in res), [{"title": r["title"], "url": r["url"]} for r in res]


def _t_news(arg, ctx):
    import web_tools as w
    items = w.get_news(arg, 6)
    if not items:
        raise RuntimeError("no headlines")
    return w.format_news(items), [{"title": i["title"], "url": i["url"]} for i in items if i.get("url")]


def _t_weather(arg, ctx):
    import web_tools as w
    d = w.get_weather_data(arg or ctx.get("city", "Bengaluru"))
    if not d.get("ok"):
        raise RuntimeError("weather offline")
    return f"{d['city']}: {d['short']}, feels {d['feels']}°C, humidity {d['humidity']}%. Next days: " + ", ".join(f"{x['day']} {x['lo']}-{x['hi']}°C rain {x['rain']}%" for x in d["days"]), []


def _t_fetch(arg, ctx):
    import web_tools as w
    url = (w.extract_urls(arg) or [arg])[0]
    return w.fetch_page_text(url)[:3000], [{"title": url[:60], "url": url}]


def _t_calc(arg, ctx):
    v = _calc(arg)
    return f"{arg} = {round(v, 6) if isinstance(v, float) else v}", []


def _t_recall(arg, ctx):
    import memory_utils
    return memory_utils.recall_block(ctx.get("user", ""), arg) or "Nothing stored yet.", []


def _t_model3d(arg, ctx):
    import library3d_utils as sk
    q, sort = sk.interpret(None, None, arg)
    items = sk.search(q, sort, 12)
    if not items:
        raise RuntimeError("no model")
    b = items[0]
    return f"{b['name']} by {b['author']} - {b['views']:,} views, {b['likes']:,} likes - {b['url']}", [{"title": b["name"], "url": b["url"]}]


def _t_flights(arg, ctx):
    import flight_utils
    r = flight_utils.build(arg)
    return r["reply"], ([{"title": "Google Flights", "url": r["google"]}] if r.get("ok") else [])


TOOLS = {"search": _t_search, "news": _t_news, "weather": _t_weather, "fetch": _t_fetch, "calc": _t_calc, "recall": _t_recall, "model3d": _t_model3d, "flights": _t_flights}
BACKUP = {"search": "news", "news": "search"}


# ----------------------------------------------------------------- planning
def make_plan(client, model, goal):
    tools = "\n".join(f"- {k}: {v}" for k, v in TOOL_HELP.items())
    try:
        r = client.chat.completions.create(model=model, temperature=0, max_tokens=500, response_format={"type": "json_object"}, messages=[
            {"role": "system", "content": f"Plan how to achieve the goal with at most 6 steps using ONLY these tools:\n{tools}\n"
                                          'Reply ONLY JSON: {"steps":[{"tool":"search","arg":"short query","why":"reason"}]}. Order steps so later ones can build on earlier results.'},
            {"role": "user", "content": goal}])
        steps = [{"tool": s["tool"], "arg": str(s.get("arg", ""))[:200], "why": str(s.get("why", ""))[:100]}
                 for s in json.loads(r.choices[0].message.content or "{}").get("steps", []) if isinstance(s, dict) and s.get("tool") in TOOLS][:6]
        if steps:
            return steps
    except Exception:
        pass
    return heuristic_plan(goal)


def heuristic_plan(goal):
    low, steps = goal.lower(), []
    if re.search(r"https?://", goal):
        steps.append({"tool": "fetch", "arg": goal, "why": "read the page"})
    if "weather" in low:
        steps.append({"tool": "weather", "arg": "", "why": "weather"})
    if re.search(r"\bnews|headline", low):
        steps.append({"tool": "news", "arg": goal, "why": "headlines"})
    if re.search(r"\bflight", low):
        steps.append({"tool": "flights", "arg": goal, "why": "flight links"})
    if not steps or re.search(r"search|find|research|compare|price|best|top", low):
        steps.append({"tool": "search", "arg": goal, "why": "look it up"})
    return steps[:6]


# ----------------------------------------------------------------- executing
def _runs_file(user):
    return _dp("users", "".join(c for c in user if c.isalnum() or c in "_-") or "user", "taskruns.json")


def history(user, limit=30):
    try:
        with open(_runs_file(user), encoding="utf-8") as f:
            return json.load(f)[-limit:][::-1]
    except Exception:
        return []


def _save_run(user, run):
    try:
        rows = json.load(open(_runs_file(user), encoding="utf-8"))
    except Exception:
        rows = []
    rows.append(run)
    json.dump(rows[-60:], open(_runs_file(user), "w", encoding="utf-8"), indent=1, ensure_ascii=False)


def run(client, model, user, goal, city="Bengaluru", on_step=None):
    """-> (context_for_the_answer, sources, steps[(tool, arg, short_result)], run_record)."""
    plan = make_plan(client, model, goal)
    rec = {"id": uuid.uuid4().hex[:8], "goal": goal[:300], "started": datetime.now().isoformat(timespec="seconds"), "steps": []}
    ctx_text, sources, steps, ctx = "", [], [], {"user": user, "city": city}
    for n, st_ in enumerate(plan, 1):
        tool, arg = st_["tool"], st_["arg"]
        if on_step:
            try:
                on_step(f"step {n}/{len(plan)}: {tool}", arg)
            except Exception:
                pass
        out, src, status, used = "", [], "failed", tool
        for attempt, t_ in enumerate((tool, tool, BACKUP.get(tool))):         # try, retry once, then a backup source
            if not t_:
                break
            try:
                out, src = TOOLS[t_](arg if t_ == tool else goal, ctx)
                status, used = ("ok" if attempt == 0 else "recovered"), t_
                break
            except Exception as e:
                out = f"{t_} failed: {str(e)[:80]}"
                time.sleep(0.4 if attempt == 0 else 0)
        sources += src
        steps.append((used if status != "failed" else tool, arg, out[:200]))
        rec["steps"].append({"tool": used, "arg": arg, "why": st_["why"], "status": status, "result": out[:300]})
        ctx_text += f"[PLAN STEP {n} · {used} · {status}]\n{out[:2500]}\n\n"
    rec["finished"] = datetime.now().isoformat(timespec="seconds")
    rec["ok"] = sum(1 for s in rec["steps"] if s["status"] != "failed")
    _save_run(user, rec)
    header = f"[MULTI-STEP PLAN for: {goal[:160]}]\nUse the step results below to answer; mention any step that failed.\n"
    return header + ctx_text, sources, steps, rec
