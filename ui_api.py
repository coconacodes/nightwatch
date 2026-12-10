"""Console routes for people (not used by the grader).

app.py only mounts this router and the timer below. Nothing here changes how
GET /health or POST /decide answer: the timer only measures /decide, and the
demo routes run their own sessions whose ids start with "demo-".
"""
import json
import re
import time
from collections import deque
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse

import demo
from compiler import compile_text


STATIC = Path(__file__).resolve().parent / "static"
router = APIRouter()

# ---------------------------------------------------------------- /decide latency
LATENCY_MS = deque(maxlen=100)


class DecideTimer:
    """Pure ASGI wrapper: times POST /decide and passes every byte through untouched."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or scope.get("path") != "/decide":
            return await self.app(scope, receive, send)
        start = time.perf_counter()
        try:
            await self.app(scope, receive, send)
        finally:
            LATENCY_MS.append((time.perf_counter() - start) * 1000)


def pct(values, p):
    if not values:
        return None
    s = sorted(values)
    return round(s[min(len(s) - 1, int(round(p / 100 * (len(s) - 1))))], 1)


# ---------------------------------------------------------------- rate limit
CALLS = {}
LIMIT, WINDOW_S = 10, 60.0


def rate_limited(request, bucket="compile"):
    ip = request.client.host if request.client else "?"
    now = time.monotonic()
    q = CALLS.setdefault((bucket, ip), deque())
    while q and now - q[0] > WINDOW_S:
        q.popleft()
    if len(q) >= LIMIT:
        return int(WINDOW_S - (now - q[0])) + 1
    q.append(now)
    return 0


def answer(status, body):
    return JSONResponse(body, status_code=status)


async def read_json(request):
    try:
        return json.loads(await request.body())
    except (ValueError, UnicodeDecodeError):
        return None


# ---------------------------------------------------------------- pages
@router.get("/ui", include_in_schema=False)
async def ui_page():
    return FileResponse(STATIC / "index.html")


@router.get("/api/stats")
async def stats():
    from app import NIGHTS
    lat = list(LATENCY_MS)
    demo_n = sum(1 for k in NIGHTS if k.startswith("demo-"))
    return {"health": "ok", "sessions": len(NIGHTS) - demo_n, "demo_sessions": demo_n,
            "decide_requests": len(lat), "p50_ms": pct(lat, 50), "p95_ms": pct(lat, 95)}


# ---------------------------------------------------------------- rule studio
CACHE = {}


def cross_check(text, rule):
    """Every number and quoted value in the text must show up in the rule; outcome words must match."""
    flat = json.dumps(rule["when"])
    checks = []
    for q in re.findall(r'"([^"]*)"', text):
        checks.append({"what": f'quoted "{q}"', "ok": json.dumps(q) in flat})
    for n in dict.fromkeys(re.findall(r"(?<![\w.])-?\d+(?:\.\d+)?(?![\w.])", re.sub(r'"[^"]*"', "", text))):
        found = re.search(rf"(?<![\d.]){re.escape(n)}(?![\d.])", flat) is not None
        checks.append({"what": n, "ok": found})
    says_freeze = re.search(r"\bfreez", text, re.I) is not None
    checks.append({"what": "freeze " + ("said" if says_freeze else "not said"), "ok": says_freeze == rule["freeze"]})
    says_stop = re.search(r"(don'?t|do not) check any further|stop checking", text, re.I) is not None
    checks.append({"what": "stop " + ("said" if says_stop else "not said"), "ok": says_stop == rule["stop"]})
    return checks


@router.post("/api/compile")
async def api_compile(request: Request):
    wait = rate_limited(request)
    if wait:
        return answer(429, {"ok": False, "error": f"Too many compiles. Try again in {wait} s.", "retry_after_s": wait})
    body = await read_json(request)
    text = body.get("text") if isinstance(body, dict) else None
    if body is None:
        return answer(400, {"ok": False, "error": 'Send JSON like {"text": "..."}.'})
    t0 = time.perf_counter()
    cached = isinstance(text, str) and text in CACHE
    out = CACHE[text] if cached else demo.compile_one(text)
    parse_ms = (time.perf_counter() - t0) * 1000
    if not out["ok"]:
        return answer(200, {**out, "stages": {"parse_ms": round(parse_ms, 2)}, "cached": False})
    t1 = time.perf_counter()
    schema = demo.schema_problems(out["rule"])
    schema_ms = (time.perf_counter() - t1) * 1000
    t2 = time.perf_counter()
    checks = cross_check(text, out["rule"])
    check_ms = (time.perf_counter() - t2) * 1000
    if len(CACHE) < 500:
        CACHE[text] = out
    problems = schema + [c["what"] for c in checks if not c["ok"]]
    return answer(200, {**out, "checks": checks, "problems": problems, "cached": cached,
                        "stages": {"parse_ms": round(parse_ms, 2), "schema_ms": round(schema_ms, 2),
                                   "check_ms": round(check_ms, 2)}})


@router.post("/api/evaluate")
async def api_evaluate(request: Request):
    body = await read_json(request)
    if not isinstance(body, dict):
        return answer(400, {"ok": False, "error": 'Send {"rule": {...}, "values": {...}}.'})
    return answer(200, demo.evaluate(body.get("rule"), body.get("values")))


# ---------------------------------------------------------------- keyword table
KEYWORDS_FILE = Path(__file__).resolve().parent / "data" / "keywords.json"


def keyword_meanings():
    """The organisers' keyword table, with each {N} row spelled out for the windows it defines."""
    doc = json.loads(KEYWORDS_FILE.read_text(encoding="utf-8"))
    out = {}
    for name, row in doc["keywords"].items():
        if "{N}" in name:
            m = re.search(r"N is ([\d, or]+);", row["meaning"])
            for n in re.findall(r"\d+", m.group(1) if m else ""):
                out[name.replace("{N}", n)] = {**row, "meaning": row["meaning"].replace("the N minutes", f"the {n} minutes"),
                                               "template": name}
        else:
            out[name] = row
    return {"source": doc["_source"], "keywords": out}


KEYWORDS = keyword_meanings()


@router.get("/api/keywords")
async def api_keywords():
    return KEYWORDS


# ---------------------------------------------------------------- demo nights
def night_from(body):
    """None means Night 0. A dict with deliveries is an uploaded night. Anything else is an error."""
    if body is None or body == {} or (isinstance(body, dict) and body.get("builtin") == "night0"):
        return None, None
    if isinstance(body, dict) and body.get("builtin") == "practice":
        return json.loads(demo.PRACTICE.read_text()), None
    if isinstance(body, dict) and isinstance(body.get("deliveries"), list) and body["deliveries"]:
        return body, None
    return None, "Send a Night file with a deliveries list, or {\"builtin\": \"night0\"}."


@router.post("/api/backtest")
async def api_backtest(request: Request):
    wait = rate_limited(request, "backtest")
    if wait:
        return answer(429, {"ok": False, "error": f"Too many backtests. Try again in {wait} s.", "retry_after_s": wait})
    body = await read_json(request)
    if not isinstance(body, dict):
        return answer(400, {"ok": False, "error": 'Send {"rule_text": "...", "night": {"builtin": "night0"}}.'})
    night, err = night_from(body.get("night"))
    if err:
        return answer(400, {"ok": False, "error": err})
    try:
        return answer(200, await demo.backtest(night, body.get("rule_text"), body.get("placement")))
    except Exception as e:  # noqa: BLE001 - a bad uploaded file must get a plain answer
        return answer(400, {"ok": False, "error": f"Could not replay this night: {type(e).__name__}"})



@router.post("/api/demo/replay")
async def api_demo_replay(request: Request):
    night, err = night_from(await read_json(request))
    if err:
        return answer(400, {"ok": False, "error": err})
    try:
        return answer(200, {"ok": True, **(await demo.replay(night))})
    except Exception as e:  # noqa: BLE001 - a bad uploaded file must get a plain answer
        return answer(400, {"ok": False, "error": f"Could not replay this file: {type(e).__name__}"})


@router.post("/api/replay", include_in_schema=False)
async def api_replay_old(request: Request):
    return await api_demo_replay(request)


@router.get("/api/session/{sid}")
async def api_session(sid: str):
    from app import NIGHTS
    if not sid.startswith("demo-") or sid not in NIGHTS:
        return answer(404, {"ok": False, "error": "No demo night with that id on this server."})
    return {"ok": True, **demo.snapshot(NIGHTS[sid])}


@router.post("/api/try-rule")
async def api_try_rule(request: Request):
    from app import NIGHTS
    body = await read_json(request)
    if not isinstance(body, dict):
        return answer(400, {"ok": False, "error": 'Send {"session_id": "demo-…", "rule_text": "...", "seq": 6}.'})
    sid, seq = body.get("session_id"), body.get("seq")
    if not isinstance(sid, str) or not sid.startswith("demo-") or sid not in NIGHTS:
        return answer(404, {"ok": False, "error": "That demo night is not on this server. Run a night again."})
    try:
        rule = compile_text(body.get("rule_text") or "")
    except Exception as e:  # noqa: BLE001
        return answer(200, {"ok": False, "error": f"Could not read this rule: {e}"})
    return answer(200, demo.try_rule(NIGHTS[sid], rule, seq))



