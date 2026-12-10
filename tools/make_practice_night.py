"""Write data/practice_night.json: a longer practice night made by our team for testing the console.

It is NOT an organisers' night and carries no expected answers, so the console shows no score
for it. Every decision shown for it comes from the real engine when the night is replayed.
Run:  python tools/make_practice_night.py
"""
import json
from datetime import datetime, timedelta
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data" / "practice_night.json"
DAY = "2026-12-10"
BASE = datetime.fromisoformat(f"{DAY}T22:30:00+06:00")


def at(hhmm, plus_s=0):
    h, m = map(int, hhmm.split(":"))
    t = BASE.replace(hour=h, minute=m)
    if h < 12:
        t += timedelta(days=1)                  # after midnight belongs to the next calendar day
    return (t + timedelta(seconds=plus_s)).isoformat()


def cust(cid, segment, age, active, avg, home="Rajshahi", age_days=900):
    return {"id": cid, "segment": segment, "age_band": age, "account_age_days": age_days,
            "last_active_days": active, "avg_monthly_out": avg, "home_geo": home}


RIMA = cust("C-201", "STUDENT", "18-25", 2, 15000)
TANVIR = cust("C-301", "SALARIED", "26-35", 1, 40000, "Dhaka")
NASRIN = cust("C-302", "BUSINESS", "36-45", 1, 120000, "Khulna")
JOY = cust("C-303", "GENERAL", "26-35", 3, 20000, "Rajshahi")
SUMI = cust("C-304", "EXPAT_FAMILY", "46-59", 5, 35000, "Sylhet")
FAHIM = cust("C-401", "SALARIED", "26-35", 1, 30000, "Dhaka")
ABBA = cust("C-501", "ELDERLY", "60+", 410, 8000, "Bogura", 7000)

RULES_1 = {"version": "P-1", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": [
    {"id": "P-ATO-01", "priority": 10, "enabled": True, "text":
     "If the customer's SIM was swapped 60 minutes ago or less, and it's a transfer to a payee they have never paid before, and the amount is 20000 Taka or more, then decline it as an account takeover, freeze the account, and don't check any further rules."},
    {"id": "P-MULE-01", "priority": 20, "enabled": True, "text":
     "Hold it for the analysts as mule activity and keep checking the rest if the number of different accounts that sent transfers to this payee in the 60 minutes before this one, counting this transfer too, is 3 or more."},
    {"id": "P-CARD-01", "priority": 30, "enabled": True, "text":
     "Decline it as card testing when the same card already made 3 or more card payments of 100 Taka or less in the 10 minutes before this one."},
    {"id": "P-SCAM-01", "priority": 40, "enabled": True, "text":
     "If the memo contains any of these, ignoring case: \"lottery\", \"prize\", \"bonus\", then hold it as a social engineering scam, and keep checking the rest."},
]}
RULES_2 = {"version": "P-2", "default": RULES_1["default"], "rules": RULES_1["rules"] + [
    {"id": "P-DORM-01", "priority": 50, "enabled": True, "text":
     "If the customer was last active 180 days ago or more and the amount is 10000 Taka or more, hold it for the analysts as dormant reactivation."},
]}

PAYEE_SHAPLA = {"account_id": "M-900", "bank": "Pioneer Bank", "name": "Shapla Enterprise", "first_seen": None}


def transfer(c, acct, amount, payee, device, geo="Dhaka", memo=None, rail="NPSB"):
    ev = {"type": "TRANSFER", "customer": c, "account_id": acct, "amount": amount, "rail": rail,
          "device_id": device, "geo": geo, "counterparty": payee}
    if memo is not None:
        ev["memo"] = memo
    return ev


def card(amount, mode="ONLINE", merchant=("MR-88", "DIGITAL_GOODS", "US")):
    return {"type": "CARD_TXN", "customer": FAHIM, "account_id": "A-401", "amount": amount, "card_id": "K-55",
            "merchant": {"id": merchant[0], "category": merchant[1], "country": merchant[2]}, "entry_mode": mode}


# (time, event body, delivery wave). Seq numbers follow this order.
PLAN = [
    ("22:30", {"type": "SESSION_START", "config": {
        "night_start": at("22:30"), "night_end": at("04:00"), "hold_capacity_per_hour": 2, "gap_timeout_ms": 1500,
        "accounts": [{"account_id": a, "customer_id": c, "balance": b} for a, c, b in [
            ("A-201", "C-201", 90000), ("A-301", "C-301", 60000), ("A-302", "C-302", 250000), ("A-303", "C-303", 30000),
            ("A-304", "C-304", 45000), ("A-401", "C-401", 20000), ("A-501", "C-501", 300000)]],
        "rules": RULES_1}}, "seq"),
    ("22:52", {"type": "LOGIN", "customer": RIMA, "device_id": "D-x91", "geo": "Dhaka", "success": False}, "ooo"),
    ("22:54", {"type": "LOGIN", "customer": RIMA, "device_id": "D-x91", "geo": "Dhaka", "success": False}, "ooo"),
    ("23:05", {"type": "SIM_SWAP", "customer": RIMA}, "seq"),
    ("23:20", transfer(RIMA, "A-201", 45000, {"account_id": "X-310", "bank": "Eastern Bank", "name": "Quick Pay Store", "first_seen": None}, "D-x91"), "seq"),
    ("23:26", {"type": "MFS_CASHOUT", "customer": RIMA, "account_id": "A-201", "amount": 5000, "agent_id": "AG-17", "geo": "Dhaka"}, "seq"),
    ("00:10", transfer(TANVIR, "A-301", 8000, PAYEE_SHAPLA, "D-t01"), "seq"),
    ("00:22", transfer(NASRIN, "A-302", 12000, PAYEE_SHAPLA, "D-n07", "Khulna"), "seq"),
    ("00:35", transfer(JOY, "A-303", 9500, PAYEE_SHAPLA, "D-j33", "Rajshahi"), "seq"),
    ("00:41", transfer(SUMI, "A-304", 11000, PAYEE_SHAPLA, "D-s12", "Sylhet"), "seq"),
    ("00:50", transfer(NASRIN, "A-302", 25000, {"account_id": "X-555", "bank": "City Bank", "name": "Lucky Draw BD", "first_seen": None},
                       "D-n07", "Khulna", memo="Lottery prize processing fee"), "seq"),
    ("01:02", card(50), "seq"),
    ("01:04", card(80), "seq"),
    ("01:05", card(60), "seq"),
    ("01:07", card(90), "seq"),
    ("01:30", {"type": "SALARY_CREDIT", "customer": FAHIM, "account_id": "A-401", "amount": 50000, "source": "Grameen Software Ltd"}, "seq"),
    ("01:40", {"type": "BILL_PAY", "customer": TANVIR, "account_id": "A-301", "amount": 2500, "biller_category": "ELECTRICITY"}, "seq"),
    ("02:00", {"type": "RULES_UPDATE", "rules": RULES_2}, "seq"),
    ("02:15", {"type": "MFS_CASHOUT", "customer": ABBA, "account_id": "A-501", "amount": 40000, "agent_id": "AG-02", "geo": "Bogura"}, "seq"),
    ("02:30", transfer(JOY, "A-303", 200000, {"account_id": "X-120", "bank": "Sonali Bank", "name": "Rahim Motors", "first_seen": "2025-03-02"}, "D-j33", "Rajshahi"), "seq"),
    ("03:00", {"type": "ANALYST_VERDICT", "ref_seq": 9, "verdict": "FRAUD"}, "seq"),
    ("03:02", {"type": "ANALYST_VERDICT", "ref_seq": 10, "verdict": "LEGIT"}, "seq"),
    ("03:10", {"type": "REMITTANCE_IN", "customer": TANVIR, "account_id": "A-301", "amount": 25000, "source_country": "SA"}, "seq"),
    ("03:20", transfer(TANVIR, "A-301", 3000, {"account_id": "X-044", "bank": "BRAC Bank", "name": "Ammu", "first_seen": "2024-01-15"}, "D-t01", rail="BEFTN"), "seq"),
    ("03:59", {"type": "SESSION_END"}, "seq"),
]


def build():
    deliveries = []
    for seq, (hhmm, body, wave) in enumerate(PLAN, start=1):
        ev = {"session_id": "PRACTICE", "seq": seq, "ts": at(hhmm), "received_at": at(hhmm, 3), **body}
        d = {"wave": wave, "event": ev}
        if wave == "ooo":
            d["block"] = 0
        deliveries.append(d)
    # the payment gateway retried seq 8: the same event arrives a second time, after seq 9
    retry = json.loads(json.dumps(deliveries[7]))
    deliveries.insert(9, retry)
    return {"night": "Practice night (team-made, no expected answers)", "path": "practice",
            "note": "Made by the team with tools/make_practice_night.py to exercise the console. Not an organisers' night.",
            "waves": [{"kind": "ooo", "order": [3, 2]}], "deliveries": deliveries}


if __name__ == "__main__":
    OUT.write_text(json.dumps(build(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {OUT} with {len(PLAN)} events")
