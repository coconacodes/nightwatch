"""Tests for the console routes (ui_api.py). Run: python tests/test_ui.py"""
import asyncio
import json
import os
import sys

import httpx

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ui_api  # noqa: E402
from app import NIGHTS, app  # noqa: E402

XSS = "<img src=x onerror=alert(1)>"
results = []


def ok(name, cond, detail=""):
    results.append(cond)
    print(("PASS " if cond else "FAIL ") + name + (f"  ({detail})" if detail and not cond else ""))


async def main():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t", timeout=20) as c:
        # graded endpoints still answer as before
        r = await c.get("/health")
        ok("GET /health unchanged", r.status_code == 200 and r.json() == {"status": "ok"})
        r = await c.post("/decide", content=b"{bad")
        ok("POST /decide malformed JSON still 400", r.status_code == 400 and r.json() == {"error": "MALFORMED_JSON"})

        # replay of the built-in night
        r = await c.post("/api/demo/replay", json={"builtin": "night0"})
        j = r.json()
        ok("replay Night 0: 7/7 match", r.status_code == 200 and j["passed"] == 7 and j["total"] == 7, j.get("passed"))
        ok("replay uses a demo- session id", j["session_id"].startswith("demo-"))
        ok("rows come back in arrival order with latency", [x["arrival"] for x in sorted(j["rows"], key=lambda x: x["arrival"])] == list(range(1, 8))
           and all("latency_ms" in x for x in j["rows"]))
        sid = j["session_id"]

        # keyword table: the organisers' meanings, with {N} rows spelled out
        r = await c.get("/api/keywords")
        kw = r.json()["keywords"]
        ok("keyword table has the organisers' meaning for f.failed_logins_45m",
           "45 minutes before this event" in kw["f.failed_logins_45m"]["meaning"])
        import engine
        ok("keyword table and engine agree on every feature and built-in",
           set(engine.FEATURES) | set(engine.BUILTINS) == {k for k, v in kw.items() if v["kind"] in ("feature", "built-in")})

        # backtest: the night replayed with and without a new rule, both through /decide
        ui_api.CALLS.clear()
        r = await c.post("/api/backtest", json={"rule_text": "Hold it as a social engineering scam if the memo contains any of these: \"bonus\". Keep checking the rest.",
                                                "night": {"builtin": "night0"}})
        bt = r.json()
        ev6 = next(e for e in bt["events"] if e["seq"] == 6)
        ok("backtest on Night 0: the new rule fires on seq 6 and adds its reason",
           r.status_code == 200 and bt["summary"]["fired"] == 1 and ev6["after"]["reason_codes"] == ["ACCOUNT_TAKEOVER", "SOCIAL_ENGINEERING_SCAM"]
           and ev6["before"]["reason_codes"] == ["ACCOUNT_TAKEOVER"], json.dumps(bt.get("summary")))
        ok("backtest baseline still 7/7", bt["baseline"] == {"passed": 7, "total": 7})
        r = await c.post("/api/backtest", json={"rule_text": "nonsense", "night": {"builtin": "night0"}})
        ok("backtest with an unreadable rule says so", r.status_code == 200 and r.json()["ok"] is False)
        r = await c.post("/api/backtest", json={"rule_text": "x", "night": {"nope": 1}})
        ok("backtest with a bad night is a 400", r.status_code == 400)

        # the team-made practice night replays through the real engine and has no expected answers
        r = await c.post("/api/demo/replay", json={"builtin": "practice"})
        pj = r.json()
        dec = {x["seq"]: x["response"].get("decision") for x in pj["rows"]}
        ok("practice night replays: holds, declines, a freeze, capacity overflow",
           r.status_code == 200 and pj["total"] == 0 and dec[5] == "DECLINE" and dec[9] == "HOLD" and dec[15] == "DECLINE"
           and "A-201" in pj["snapshot"]["frozen"] and any(x["response"].get("reason_codes") == ["HOLD_CAPACITY_EXCEEDED"] for x in pj["rows"]))

        # session snapshot: demo only
        r = await c.get(f"/api/session/{sid}")
        ok("snapshot of a demo night", r.status_code == 200 and r.json()["balances"] == {"A-113": 65000})
        r = await c.get("/api/session/S-014")
        ok("a non-demo session id is refused (404)", r.status_code == 404)
        NIGHTS["S-REAL"] = NIGHTS[sid]
        r = await c.get("/api/session/S-REAL")
        ok("a live grader-style id is refused even when it exists", r.status_code == 404)
        NIGHTS.pop("S-REAL")
        r = await c.post("/api/try-rule", json={"session_id": "S-014", "seq": 6, "rule_text": "x"})
        ok("try-rule refuses non-demo ids", r.status_code == 404)

        # try-rule is read-only
        before = json.dumps((await c.get(f"/api/session/{sid}")).json(), sort_keys=True)
        hist = len(NIGHTS[sid].history)
        r = await c.post("/api/try-rule", json={"session_id": sid, "seq": 6, "rule_text":
                         "If the customer has failed to log in 2 or more times in the 45 minutes before this event, hold it for the analysts as an account takeover, and keep checking the rest."})
        t = r.json()
        ok("try-rule judges seq 6 with the engine's values", t["ok"] and t["matched"] and t["tree"]["seen"] == 2)
        after = json.dumps((await c.get(f"/api/session/{sid}")).json(), sort_keys=True)
        ok("try-rule leaves the night unchanged", before == after and len(NIGHTS[sid].history) == hist)

        # XSS memo comes back as plain data
        night = json.load(open(os.path.join(os.path.dirname(__file__), "..", "data", "night0.json")))
        for d in night["deliveries"]:
            if d["event"].get("memo") is not None:
                d["event"]["memo"] = XSS
                d.pop("body", None)   # the memo changes no answer, but don't claim an expected one
        r = await c.post("/api/demo/replay", json=night)
        memos = [x["event"].get("memo") for x in r.json()["rows"] if x["event"].get("memo")]
        ok("XSS memo comes back as the same plain string", r.status_code == 200 and memos == [XSS])
        ok("responses are JSON, never HTML", r.headers["content-type"].startswith("application/json"))

        r = await c.post("/api/demo/replay", json={"nope": 1})
        ok("a file without deliveries gets a plain 400", r.status_code == 400 and "deliveries" in r.json()["error"])

        # compile: checks, stages, rate limit
        ui_api.CALLS.clear()
        r = await c.post("/api/compile", json={"text": 'Decline it as card testing if the amount is at least 50000 and the memo contains any of these, ignoring case: "Cash". Don\'t check any further rules.'})
        j = r.json()
        ok("compile returns rule, checks, stages", j["ok"] and j["problems"] == [] and {"parse_ms", "schema_ms", "check_ms"} <= set(j["stages"]))
        ok("cross-check finds 50000 and \"Cash\"", {c_["what"] for c_ in j["checks"] if c_["ok"]} >= {"50000", 'quoted "Cash"'})
        r = await c.post("/api/compile", json={"text": 'Decline it as card testing if the amount is at least 50000 and the memo contains any of these, ignoring case: "Cash". Don\'t check any further rules.'})
        ok("second compile of the same text is cached", r.json()["cached"] is True)
        codes = [(await c.post("/api/compile", json={"text": "hold it"})).status_code for _ in range(10)]
        ok("rate limit: 10 per minute per IP, then 429", codes[:8] == [200] * 8 and codes[-1] == 429, codes)
        ui_api.CALLS.clear()

        r = await c.get("/api/stats")
        s = r.json()
        ok("stats report p50/p95 of /decide", s["p50_ms"] is not None and s["p95_ms"] is not None and s["decide_requests"] > 0)
        r = await c.get("/ui")
        ok("GET /ui serves the console", r.status_code == 200 and "Night Watch" in r.text)


asyncio.run(main())
print("ALL PASS" if all(results) else f"{results.count(False)} FAILED")
sys.exit(0 if all(results) else 1)
