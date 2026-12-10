"""Probe cases for the rule compiler, built from the wording conventions of Rule Language 1.7.

Each expected condition was written by hand. Run: python tests/compile_check.py
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from compiler import compile_text  # noqa: E402

CASES = [
    ("neq: is something other than",
     'If the merchant\'s category is something other than "GROCERY", hold it for the analysts as card testing and keep checking the rest.',
     {"fact": "event.merchant.category", "op": "neq", "value": "GROCERY"}, ("HOLD", "CARD_TESTING", False, False)),
    ("not_in with one element",
     'Hold it for the analysts as a dormant reactivation if the merchant\'s country is none of these: "BD". Keep checking the rest.',
     {"fact": "event.merchant.country", "op": "not_in", "value": ["BD"]}, ("HOLD", "DORMANT_REACTIVATION", False, False)),
    ("is_missing: is missing or null",
     'If the memo is missing or null, hold it for the analysts as a social engineering scam and keep checking the rest.',
     {"fact": "event.memo", "op": "is_missing", "value": None}, ("HOLD", "SOCIAL_ENGINEERING_SCAM", False, False)),
    ("not: it is not the case that",
     'If it is not the case that both the customer is aged 60 or more and the amount is less than 5000, approve it with no fraud reason and keep checking the rest.',
     {"not": {"all": [{"fact": "event.customer.age_band", "op": "eq", "value": "60+"},
                      {"fact": "event.amount", "op": "lt", "value": 5000}]}}, ("APPROVE", "NONE", False, False)),
    ("type mismatch: the string \"7000\"",
     'If the amount is equal to the string "7000", decline it as card testing and keep checking the rest.',
     {"fact": "event.amount", "op": "eq", "value": "7000"}, ("DECLINE", "CARD_TESTING", False, False)),
    ("a window the keyword table does not define reads as missing",
     'If the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 45 minutes before this one is 2 or more, hold it for the analysts as mule activity, and keep checking the rest.',
     "UNDEFINED", ("HOLD", "MULE_ACTIVITY", False, False)),
]


def undefined(cond):
    """True if the single leaf names something the keyword table lacks (so it reads as missing)."""
    from engine import known_fact
    return "fact" in cond and not known_fact(cond["fact"])


failed = 0
for name, text, want, (dec, reason, freeze, stop) in CASES:
    t = time.perf_counter()
    got = compile_text(text)
    ms = (time.perf_counter() - t) * 1000
    ok_when = undefined(got["when"]) if want == "UNDEFINED" else got["when"] == want
    ok_out = (got["decision"], got["reason"], got["freeze"], got["stop"]) == (dec, reason, freeze, stop)
    ok = ok_when and ok_out
    failed += not ok
    print(f"{'PASS' if ok else 'DIFF'} {ms:5.1f} ms  {name}")
    if not ok:
        print("   got :", json.dumps(got))
        print("   want:", json.dumps(want), dec, reason, freeze, stop)
print("ALL PASS" if not failed else f"{failed} DIFF")
sys.exit(1 if failed else 0)
