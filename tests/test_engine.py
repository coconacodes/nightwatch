"""Edge-case tests for the whole service, in-process. Run: python tests/test_engine.py"""
import asyncio
import copy
import json
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import app  # noqa: E402

CUST = {"id": "C-1", "segment": "SALARIED", "age_band": "26-35", "avg_monthly_out": 30000,
        "home_geo": "Rajshahi", "account_age_days": 1000, "last_active_days": 1}
CUST2 = dict(CUST, id="C-2")
RULES = {"version": "T", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": [
    {"id": "R-HOLD", "priority": 20, "enabled": True,
     "text": "If the amount is 20000 Taka or more, hold it for the analysts as mule activity, and keep checking the rest."},
    {"id": "R-DEC", "priority": 10, "enabled": True,
     "text": "Decline it as an account takeover and freeze the account when the amount is at least 60000. Once that matches, don't check any further rules."},
]}
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  <- {detail}"))
    if not cond:
        failures.append(name)


def ts(minute, hour=23):
    return f"2026-12-10T{hour:02d}:{minute:02d}:00+06:00"


def start(sid, capacity=5, rules=RULES, accounts=None):
    return {"session_id": sid, "seq": 1, "type": "SESSION_START", "ts": ts(0), "received_at": ts(0),
            "config": {"night_start": ts(0), "night_end": ts(59), "hold_capacity_per_hour": capacity,
                       "gap_timeout_ms": 1500,
                       "accounts": accounts or [{"account_id": "A-1", "customer_id": "C-1", "balance": 100000},
                                                {"account_id": "A-2", "customer_id": "C-2", "balance": 5000}],
                       "rules": rules}}


def transfer(sid, seq, amount, minute, rail="NPSB", cp="X-9", acct="A-1", cust=CUST):
    return {"session_id": sid, "seq": seq, "type": "TRANSFER", "ts": ts(minute), "received_at": ts(minute),
            "customer": cust, "account_id": acct, "amount": amount, "rail": rail, "device_id": "D-1", "geo": "Dhaka",
            "counterparty": {"account_id": cp, "bank": "B", "name": "N", "first_seen": None}, "memo": None}


def simple(sid, seq, typ, minute, **kw):
    e = {"session_id": sid, "seq": seq, "type": typ, "ts": ts(minute), "received_at": ts(minute)}
    e.update(kw)
    return e


async def main():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t", timeout=10) as c:
        async def post(ev):
            r = await c.post("/decide", json=ev)
            return r.status_code, r.json()

        # ---- validation
        r = await c.post("/decide", content=b"{not json")
        check("malformed json", (r.status_code, r.json()) == (400, {"error": "MALFORMED_JSON"}), r.text)
        r = await c.post("/decide", content=b"[1,2]")
        check("json array", r.json() == {"error": "MALFORMED_JSON"}, r.text)
        s, b = await post(start("V"))
        check("start ack", s == 200 and b["decision"] == "ACK", b)
        bad = transfer("V", 2, 100, 1)
        del bad["rail"]
        check("missing field", (await post(bad)) == (400, {"error": "MISSING_FIELD"}))
        for label, mut, code in [("amount 0", {"amount": 0}, "INVALID_FIELD"), ("amount float", {"amount": 1.5}, "INVALID_FIELD"),
                                 ("amount bool", {"amount": True}, "INVALID_FIELD"), ("amount str", {"amount": "10"}, "INVALID_FIELD"),
                                 ("bad rail", {"rail": "SWIFT"}, "INVALID_FIELD"), ("bad ts", {"ts": "2026-12-10 23:01"}, "INVALID_FIELD"),
                                 ("null amount", {"amount": None}, "MISSING_FIELD"), ("unknown type", {"type": "WIRE"}, "UNKNOWN_TYPE"),
                                 ("unknown account", {"account_id": "A-404"}, "UNKNOWN_ACCOUNT"),
                                 ("internal unknown cp", {"rail": "INTERNAL"}, "UNKNOWN_ACCOUNT")]:
            ev = transfer("V", 2, 100, 1)
            ev.update(mut)
            got = await post(ev)
            check(f"validation: {label}", got == (400, {"error": code}), got)
        got = await post(transfer("NOPE", 2, 100, 1))
        check("unknown session", got == (400, {"error": "UNKNOWN_SESSION"}), got)
        ev = transfer("V", 2, 100, 1)
        del ev["counterparty"]["first_seen"]
        check("first_seen key required", (await post(ev)) == (400, {"error": "MISSING_FIELD"}))

        # ---- ledger, duplicates, mismatch
        s, b = await post(transfer("V", 2, 1000, 1))
        check("approve debit", b["decision"] == "APPROVE" and b["balance_after"] == 99000, b)
        s2, b2 = await post(transfer("V", 2, 1000, 1))
        check("duplicate same answer", (s2, b2) == (s, b), b2)
        got = await post(transfer("V", 2, 1001, 1))
        check("payload mismatch", got == (409, {"error": "PAYLOAD_MISMATCH"}), got)
        s, b = await post(transfer("V", 3, 25000, 2))
        check("hold reserves", b["decision"] == "HOLD" and b["balance_after"] == 74000 and b["matched_rules"] == ["R-HOLD"]
              and b["reason_codes"] == ["MULE_ACTIVITY"], b)
        s, b = await post(simple("V", 4, "ANALYST_VERDICT", 3, ref_seq=3, verdict="FRAUD"))
        check("verdict ack", b["decision"] == "ACK", b)
        s, b = await post(transfer("V", 5, 1000, 4))
        check("fraud verdict releases hold", b["balance_after"] == 74000 + 25000 - 1000, b)
        s, b = await post(transfer("V", 6, 30000, 5, cp="X-9"))
        check("hold 2", b["decision"] == "HOLD", b)
        await post(simple("V", 7, "ANALYST_VERDICT", 6, ref_seq=6, verdict="LEGIT"))
        await post(simple("V", 8, "ANALYST_VERDICT", 7, ref_seq=6, verdict="FRAUD"))   # repeated: no effect
        s, b = await post(transfer("V", 9, 100, 8))
        check("legit captures, repeat verdict ignored", b["balance_after"] == 98000 - 30000 - 100, b)
        s, b = await post(transfer("V", 10, 200000, 9))
        check("insufficient funds", b["decision"] == "DECLINE" and b["reason_codes"] == ["INSUFFICIENT_FUNDS"]
              and b["matched_rules"] == [], b)
        s, b = await post(transfer("V", 11, 60000, 10))
        check("decline + freeze", b["decision"] == "DECLINE" and b["actions"] == [{"type": "FREEZE", "account_id": "A-1"}]
              and b["matched_rules"] == ["R-DEC"] and b["reason_codes"] == ["ACCOUNT_TAKEOVER"], b)
        s, b = await post(transfer("V", 12, 10, 11))
        check("frozen", b["reason_codes"] == ["ACCOUNT_FROZEN"], b)
        s, b = await post(simple("V", 13, "SALARY_CREDIT", 12, customer=CUST, account_id="A-1", amount=500, source="X"))
        check("money in to frozen account", b["decision"] == "APPROVE" and b["balance_after"] == 67900 + 500, b)
        s, b = await post(simple("V", 14, "LOGIN", 13, customer=CUST, device_id="D", geo="Dhaka", success=True))
        check("non-money ack", b == {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}, b)

        # ---- hold capacity
        await post(start("H", capacity=1))
        s, b = await post(transfer("H", 2, 25000, 1))
        check("first hold uses capacity", b["decision"] == "HOLD", b)
        s, b = await post(transfer("H", 3, 25000, 2))
        check("capacity exceeded", b["decision"] == "APPROVE" and b["reason_codes"] == ["HOLD_CAPACITY_EXCEEDED"]
              and b["matched_rules"] == ["R-HOLD"] and b["balance_after"] == 50000, b)

        # ---- internal transfer credits receiver
        await post(start("I"))
        s, b = await post(transfer("I", 2, 1000, 1, rail="INTERNAL", cp="A-2"))
        s, b = await post(transfer("I", 3, 6000, 2, rail="NPSB", acct="A-2", cust=CUST2))
        check("internal credit lands", b["decision"] == "APPROVE" and b["balance_after"] == 0, b)

        # ---- gap timeout + stale
        await post(start("G"))
        t0 = time.time()
        got4 = await post(transfer("G", 3, 100, 2))
        waited = time.time() - t0
        check("gap waits ~1.5s then proceeds", 1.3 < waited < 2.5 and got4[1]["decision"] == "APPROVE", (waited, got4))
        got = await post(transfer("G", 2, 100, 1))
        check("late copy of given-up seq is stale", got == (409, {"error": "STALE_SEQ"}), got)

        # ---- out of order, no loss
        await post(start("O"))
        res = await asyncio.gather(post(transfer("O", 3, 100, 2)), post(transfer("O", 2, 100, 1)))
        check("ooo processed in seq order", [r[1]["balance_after"] for r in res] == [99800, 99900], res)

        # ---- rush: 30 concurrent events, shuffled
        await post(start("R"))
        evs = [transfer("R", i, 1000, 1 + i // 3) for i in range(2, 32)]
        evs.reverse()
        res = await asyncio.gather(*(post(e) for e in evs))
        bal = sorted(r[1]["balance_after"] for r in res)
        check("rush keeps the ledger exact", bal == list(range(100000 - 30000, 100000, 1000)), bal[:3])

        # ---- isolation: same account ids, separate nights
        await post(start("S1"))
        await post(start("S2"))
        await post(transfer("S1", 2, 5000, 1))
        s, b = await post(transfer("S2", 2, 1, 1))
        check("nights are isolated", b["balance_after"] == 99999, b)

    print("ALL PASS" if not failures else f"{len(failures)} FAILED: {failures}")
    return len(failures)


if __name__ == "__main__":
    sys.exit(1 if asyncio.run(main()) else 0)
