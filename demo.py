"""Web demo helpers: compile one rule, replay one night. Not used by the grader.

A replay runs the night through the real /decide route in-process, in a single
HTTP request, so it works the same on one server or on serverless hosting.
"""
import asyncio
import json
import uuid
from pathlib import Path

import httpx

from compiler import compile_text, leaf_facts

NIGHT0 = Path(__file__).resolve().parent / "data" / "night0.json"
GRADED = ["decision", "reason_codes", "matched_rules", "actions", "balance_after", "error"]


def compile_one(text):
    if not isinstance(text, str) or not text.strip():
        return {"ok": False, "error": "Type a rule in English first."}
    if len(text) > 2000:
        return {"ok": False, "error": "That rule is too long (2000 characters max)."}
    try:
        c = compile_text(text)
    except Exception as e:  # noqa: BLE001 - show the reason instead of a stack trace
        return {"ok": False, "error": f"Could not read this rule: {e}"}
    facts = [f for f in dict.fromkeys(leaf_facts(c["when"])) if not f.startswith("event.")]
    return {"ok": True, "rule": c, "facts_read": facts}


def check(expected_status, expected, status, got):
    problems = []
    if status != expected_status:
        problems.append(f"status {status}, expected {expected_status}")
    for k in GRADED:
        if expected.get(k) != got.get(k):
            problems.append(f"{k}: got {json.dumps(got.get(k))}, expected {json.dumps(expected.get(k))}")
    for k, v in (expected.get("facts") or {}).items():
        if (got.get("facts") or {}).get(k) != v:
            problems.append(f"facts[{k}]: got {json.dumps((got.get('facts') or {}).get(k))}, expected {json.dumps(v)}")
    return problems


async def replay(night=None):
    from app import app  # late import: app imports this module
    night = night or json.loads(NIGHT0.read_text())
    sid = f"DEMO-{uuid.uuid4().hex[:6]}"
    deliveries = night["deliveries"]
    for d in deliveries:
        d["event"]["session_id"] = sid
    rows, arrival = [], 0
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://demo", timeout=10) as c:
        i = 0
        while i < len(deliveries):
            d = deliveries[i]
            if d["wave"] == "seq":
                group, i = [d], i + 1
            else:
                group = []
                while i < len(deliveries) and deliveries[i]["wave"] == d["wave"] and deliveries[i].get("block") == d.get("block"):
                    group.append(deliveries[i])
                    i += 1
                order = next((w["order"] for w in night.get("waves", []) if w["kind"] == d["wave"]), [])
                pos = {s: k for k, s in enumerate(order)}
                group.sort(key=lambda g: pos.get(g["event"]["seq"], 99))

            async def send(g, delay):
                await asyncio.sleep(delay)
                r = await c.post("/decide", json=g["event"])
                return g, r

            sent_order = []
            for g in group:
                arrival += 1
                sent_order.append(arrival)
            results = await asyncio.gather(*(send(g, k * 0.03) for k, g in enumerate(group)))
            for (g, r), arr in zip(results, sent_order):
                got = r.json()
                problems = check(g["status"], g["body"], r.status_code, got) if "body" in g else []
                ev = g["event"]
                rows.append({"arrival": arr, "seq": ev["seq"], "type": ev["type"], "wave": g["wave"],
                             "status": r.status_code, "response": got, "problems": problems,
                             "amount": ev.get("amount"), "ts": ev.get("ts")})
    rows.sort(key=lambda r: r["seq"])
    passed = sum(1 for r in rows if not r["problems"])
    return {"night": night.get("night"), "session_id": sid, "rows": rows, "passed": passed, "total": len(rows)}
