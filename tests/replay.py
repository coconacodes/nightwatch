"""Replay a night file (Night 0 format) against the service and diff every graded field.

Usage:
  python tests/replay.py tests/night0.json                 # in-process, no server needed
  python tests/replay.py tests/night0.json https://URL     # against a deployed service
"""
import asyncio
import json
import sys
import time
import uuid
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

GRADED = ["decision", "reason_codes", "matched_rules", "actions", "balance_after", "error"]


def client_for(base):
    if base:
        return httpx.AsyncClient(base_url=base, timeout=10)
    from app import app
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local", timeout=10)


def diff(expected_status, expected, status, got):
    problems = []
    if status != expected_status:
        problems.append(f"status {status} != {expected_status}")
    for k in GRADED:
        if expected.get(k) != got.get(k):
            problems.append(f"{k}: got {got.get(k)!r} want {expected.get(k)!r}")
    for k, v in (expected.get("facts") or {}).items():
        if (got.get("facts") or {}).get(k) != v:
            problems.append(f"facts[{k}]: got {(got.get('facts') or {}).get(k)!r} want {v!r}")
    return problems


async def run(path, base=None):
    night = json.loads(Path(path).read_text())
    fresh = f"T-{uuid.uuid4().hex[:6]}"         # fresh session id so reruns don't collide
    deliveries = night["deliveries"]
    for d in deliveries:
        d["event"]["session_id"] = fresh
    fails = 0
    t0 = time.time()
    async with client_for(base) as c:
        i = 0
        while i < len(deliveries):
            d = deliveries[i]
            if d["wave"] == "seq":
                group = [d]
                i += 1
            else:                                   # one out-of-order wave: same block, sent nearly together
                group = []
                while i < len(deliveries) and deliveries[i]["wave"] == d["wave"] and deliveries[i].get("block") == d.get("block"):
                    group.append(deliveries[i])
                    i += 1
                order = {s: k for k, s in enumerate(next(w["order"] for w in night["waves"] if w["kind"] == d["wave"]))}
                group.sort(key=lambda g: order.get(g["event"]["seq"], 99))

            async def send(g, delay):
                await asyncio.sleep(delay)
                r = await c.post("/decide", json=g["event"])
                return g, r
            results = await asyncio.gather(*(send(g, k * 0.03) for k, g in enumerate(group)))
            for g, r in results:
                got = r.json()
                probs = diff(g["status"], g["body"], r.status_code, got)
                tag = "PASS" if not probs else "FAIL"
                fails += bool(probs)
                print(f"{tag} seq={g['event']['seq']:>3} {g['event']['type']:<15} {r.status_code} {got.get('decision', got.get('error'))}"
                      + ("" if not probs else "  <- " + "; ".join(probs)))
    print(f"{'ALL PASS' if not fails else f'{fails} FAILED'} in {time.time() - t0:.2f}s")
    return fails


if __name__ == "__main__":
    sys.exit(1 if asyncio.run(run(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)) else 0)
