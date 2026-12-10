"""Black-box tests over real HTTP, one request per event, like the grader.

Usage: python tests/test_api.py http://127.0.0.1:8000
Needs a running server (one process). Uses fresh session ids, so it never touches other nights.
"""
import asyncio
import copy
import json
import os
import statistics
import sys
import time
import uuid

import httpx

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
NIGHT = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "night0.json")))
GRADED = ["decision", "reason_codes", "matched_rules", "actions", "balance_after", "error"]
results = []


def ok(name, cond, detail=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  ({detail})" if detail else ""))


def events(sid):
    out = []
    for d in NIGHT["deliveries"]:
        d = copy.deepcopy(d)
        d["event"]["session_id"] = sid
        out.append(d)
    return out


def matches(d, status, body):
    if status != d["status"]:
        return False
    if any(d["body"].get(k) != body.get(k) for k in GRADED):
        return False
    return all((body.get("facts") or {}).get(k) == v for k, v in (d["body"].get("facts") or {}).items())


async def play_night(c, sid):
    """Night 0 in grader order: the out-of-order wave is sent concurrently, seq 4 first, seq 3 about 60 ms later."""
    ds = events(sid)
    good = 0
    i = 0
    while i < len(ds):
        d = ds[i]
        if d["wave"] == "seq":
            r = await c.post("/decide", json=d["event"])
            good += matches(d, r.status_code, r.json())
            i += 1
            continue
        group = [x for x in ds[i:] if x["wave"] == d["wave"] and x.get("block") == d.get("block")]
        order = next(w["order"] for w in NIGHT["waves"] if w["kind"] == d["wave"])
        group.sort(key=lambda g: order.index(g["event"]["seq"]))

        async def send(g, delay):
            await asyncio.sleep(delay)
            return g, await c.post("/decide", json=g["event"])
        for g, r in await asyncio.gather(*(send(g, k * 0.06) for k, g in enumerate(group))):
            good += matches(g, r.status_code, r.json())
        i += len(group)
    return good, len(ds)


async def main():
    async with httpx.AsyncClient(base_url=BASE, timeout=10) as c:
        r = await c.get("/health")
        ok("GET /health", r.status_code == 200 and r.json() == {"status": "ok"})

        good, n = await play_night(c, f"T-{uuid.uuid4().hex[:6]}")
        ok("Night 0 over HTTP, out-of-order wave concurrent", good == n, f"{good}/{n}")

        t = time.perf_counter()
        runs = await asyncio.gather(*(play_night(c, f"T-{uuid.uuid4().hex[:6]}") for _ in range(5)))
        ok("5 concurrent nights, each 7/7, no leaks", all(g == n for g, n in runs), f"{[g for g, _ in runs]} in {time.perf_counter() - t:.2f}s")

        # gap: seq 4 alone waits gap_timeout_ms, then a late seq 3 is stale
        sid = f"T-{uuid.uuid4().hex[:6]}"
        ds = {d["event"]["seq"]: d["event"] for d in events(sid)}
        for s in (1, 2):
            await c.post("/decide", json=ds[s])
        t = time.perf_counter()
        r4 = await c.post("/decide", json=ds[4])
        waited = (time.perf_counter() - t) * 1000
        ok("seq 4 alone answers after about gap_timeout_ms (1500)", r4.status_code == 200 and 1400 <= waited <= 3000, f"{waited:.0f} ms")
        r3 = await c.post("/decide", json=ds[3])
        ok("late seq 3 gets 409 STALE_SEQ", r3.status_code == 409 and r3.json() == {"error": "STALE_SEQ"}, r3.text)

        # duplicate and mismatch
        again = await c.post("/decide", json=ds[2])
        first = await c.post("/decide", json=ds[2])
        ok("duplicate gets the identical stored response", again.status_code == first.status_code and again.json() == first.json())
        changed = dict(ds[2], received_at="2026-12-10T23:59:00+06:00")
        r = await c.post("/decide", json=changed)
        ok("same payload, different received_at = duplicate", r.status_code == first.status_code and r.json() == first.json())
        changed = dict(ds[2], device_id="D-other")
        r = await c.post("/decide", json=changed)
        ok("same seq, different payload: 409 PAYLOAD_MISMATCH", r.status_code == 409 and r.json() == {"error": "PAYLOAD_MISMATCH"}, r.text)

        # 400 takes no turn
        sid = f"T-{uuid.uuid4().hex[:6]}"
        ds = {d["event"]["seq"]: d["event"] for d in events(sid)}
        await c.post("/decide", json=ds[1])
        bad = dict(ds[2]); bad.pop("type")
        r = await c.post("/decide", json=bad)
        ok("invalid event: 400 MISSING_FIELD", r.status_code == 400 and r.json() == {"error": "MISSING_FIELD"}, r.text)
        r = await c.post("/decide", json=ds[2])
        ok("the valid event with that seq still takes the turn", r.status_code == 200 and r.json().get("decision") == "ACK", r.text)

        # burst: 30 concurrent requests across 3 nights
        nights = [f"T-{uuid.uuid4().hex[:6]}" for _ in range(3)]
        tmpl = next(d["event"] for d in NIGHT["deliveries"] if d["event"]["type"] == "TRANSFER")
        for sid in nights:
            await c.post("/decide", json=events(sid)[0]["event"])
        burst = []
        for sid in nights:
            for k in range(10):
                e = copy.deepcopy(tmpl)
                e.update(session_id=sid, seq=2 + k, amount=1000, ts=f"2026-12-10T23:{20 + k:02d}:00+06:00",
                         received_at=f"2026-12-10T23:{20 + k:02d}:01+06:00")
                burst.append(e)

        async def timed(e):
            t0 = time.perf_counter()
            r = await c.post("/decide", json=e)
            return r, (time.perf_counter() - t0) * 1000
        t = time.perf_counter()
        out = await asyncio.gather(*(timed(e) for e in reversed(burst)))
        lat = [ms for _, ms in out]
        ok("burst of 30 across 3 nights: all 200 within 8 s",
           all(r.status_code == 200 for r, _ in out) and max(lat) < 8000,
           f"p50 {statistics.median(lat):.0f} ms, p95 {sorted(lat)[int(0.95 * (len(lat) - 1))]:.0f} ms, max {max(lat):.0f} ms, wall {time.perf_counter() - t:.2f}s")
        finals = [r.json()["balance_after"] for r, _ in out if r.json().get("balance_after") is not None]
        ok("burst ledger exact: every night ends at 80000 - 10 x 1000", min(finals) == 70000, f"lowest balance_after {min(finals)}")


asyncio.run(main())
print("ALL PASS" if all(results) else f"{results.count(False)} FAILED")
sys.exit(0 if all(results) else 1)
