"""Compiler cases with hand-written expected rules. all/any children may be in any order.

Expected values follow the keyword table (Rule Language 2). A fact the table does not define is
written "UNDEFINED": any name the engine does not know passes, because it reads as missing.
Run: python tests/test_compiler.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from compiler import compile_text  # noqa: E402
from engine import known_fact  # noqa: E402

L = lambda f, op, v=None: {"fact": f, "op": op, "value": v}  # noqa: E731
ALL = lambda *k: {"all": list(k)}  # noqa: E731
ANY = lambda *k: {"any": list(k)}  # noqa: E731
NOT = lambda k: {"not": k}  # noqa: E731

CASES = [
    ("2 small card payments",
     "Hold it for the analysts as card testing and keep checking the rest when the same card already made 3 or more card payments of 100 Taka or less in the 10 minutes before this one.",
     L("f.small_card_10m", "gte", 3), "HOLD", "CARD_TESTING", False, False),
    ("3 memo words and elderly",
     'If the memo contains any of these, ignoring case: "invest", "bonus", and the customer is one of the elderly customers, decline it as a social engineering scam and don\'t check any further rules.',
     ALL(L("event.memo", "contains_any", ["invest", "bonus"]), L("event.customer.segment", "eq", "ELDERLY")), "DECLINE", "SOCIAL_ENGINEERING_SCAM", False, True),
    ("4 senders to this payee",
     "Decline it as mule activity, freeze the account, and don't check any further rules if the number of different accounts that sent transfers to this payee in the 60 minutes before this one, counting this transfer too, is 4 or more.",
     L("f.senders_to_cp_60m", "gte", 4), "DECLINE", "MULE_ACTIVITY", True, True),
    ("5 risk score (undefined)",
     "When the customer's risk score is more than 80, decline it as an account takeover and keep checking the rest.",
     L("UNDEFINED", "gt", 80), "DECLINE", "ACCOUNT_TAKEOVER", False, False),
    ("6 none of BD and online",
     'Approve it with no fraud reason and keep checking the rest if the merchant\'s country is none of these: "BD", and the payment was made online.',
     ALL(L("event.merchant.country", "not_in", ["BD"]), L("event.entry_mode", "eq", "ONLINE")), "APPROVE", "NONE", False, False),
    ("7 dormant and Dhaka hour",
     "If the account was last active more than 365 days before tonight and the hour on a Dhaka clock is less than 5, hold it as a dormant reactivation and keep checking the rest.",
     ALL(L("event.customer.last_active_days", "gt", 365), L("txn.hour", "lt", 5)), "HOLD", "DORMANT_REACTIVATION", False, False),
    ("8 not both",
     "Hold it as mule activity and keep checking the rest when it is not the case that both the payee was first paid more than 30 days ago and the rail is one of INTERNAL, NPSB.",
     NOT(ALL(L("counterparty.first_seen_days", "gt", 30), L("event.rail", "in", ["INTERNAL", "NPSB"]))), "HOLD", "MULE_ACTIVITY", False, False),
    ("9 memo missing and amount",
     "If the memo is missing or null and the amount is at least 20000 Taka, hold it as a social engineering scam and keep checking the rest.",
     ALL(L("event.memo", "is_missing"), L("event.amount", "gte", 20000)), "HOLD", "SOCIAL_ENGINEERING_SCAM", False, False),
    ("10 the string 7000",
     'Decline it with no fraud reason and don\'t check any further rules when the amount equals the string "7000".',
     L("event.amount", "eq", "7000"), "DECLINE", "NONE", False, True),
    ("11 undefined 7-minute window",
     "Hold it as account takeover and keep checking the rest when the account made 2 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 7 minutes before this one.",
     L("UNDEFINED", "gte", 2), "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("12 out sum 30m including this one",
     "Decline it as mule activity and don't check any further rules when the total amount of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from this account in the 30 minutes before this one, counting this payment too, is more than 100000 Taka.",
     L("f.out_sum_30m_inc", "gt", 100000), "DECLINE", "MULE_ACTIVITY", False, True),
    # ---- ten more, from the Rule Language 1.7 conventions (expected written by hand first)
    ("13 case 2 reworded: outcome last, two sentences",
     "When the same card already made 3 or more card payments of 100 Taka or less in the 10 minutes before this one, hold it for the analysts as card testing. Keep checking the rest.",
     L("f.small_card_10m", "gte", 3), "HOLD", "CARD_TESTING", False, False),
    ("14 neq: is something other than",
     'If the payee\'s bank is something other than "Eastern Bank", hold it as mule activity and keep checking the rest.',
     L("event.counterparty.bank", "neq", "Eastern Bank"), "HOLD", "MULE_ACTIVITY", False, False),
    ("15 either ... or",
     "Decline it as card testing and keep checking the rest if either the amount is more than 9000 or the card was used online.",
     ANY(L("event.amount", "gt", 9000), L("event.entry_mode", "eq", "ONLINE")), "DECLINE", "CARD_TESTING", False, False),
    ("16 nested three deep",
     "Hold it as an account takeover and keep checking the rest if all of these are true: the amount is at least 10000, and either the customer is a student or it is not the case that the customer is aged 60 or more.",
     ALL(L("event.amount", "gte", 10000), ANY(L("event.customer.segment", "eq", "STUDENT"), NOT(L("event.customer.age_band", "eq", "60+")))), "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("17 empty list of values",
     "Approve it with no fraud reason if the rail is one of an empty list of values, which is never true. Keep checking the rest.",
     L("event.rail", "in", []), "APPROVE", "NONE", False, False),
    ("18 empty list of conditions",
     "Hold it as mule activity and keep checking the rest if all of an empty list of conditions are met, which is always true.",
     ALL(), "HOLD", "MULE_ACTIVITY", False, False),
    ("19 Bangla in quotes",
     'If the memo contains any of these, ignoring case: "টাকা", "বোনাস", hold it as a social engineering scam and keep checking the rest.',
     L("event.memo", "contains_any", ["টাকা", "বোনাস"]), "HOLD", "SOCIAL_ENGINEERING_SCAM", False, False),
    ("20 the number 1 against a text field",
     "If the customer's segment is equal to the number 1, decline it as card testing and keep checking the rest.",
     L("event.customer.segment", "eq", 1), "DECLINE", "CARD_TESTING", False, False),
    ("21 outcome first, stop in a second sentence",
     "Decline it as mule activity and freeze the account when the total amount of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 60 minutes before this one is 50000 or more. Don't check any further rules.",
     L("f.out_sum_60m", "gte", 50000), "DECLINE", "MULE_ACTIVITY", True, True),
    ("22 none of, two values",
     'If the merchant\'s category is none of these: "GROCERY", "PHARMACY", hold it for the analysts as card testing and keep checking the rest.',
     L("event.merchant.category", "not_in", ["GROCERY", "PHARMACY"]), "HOLD", "CARD_TESTING", False, False),
]


def same(got, want):
    if isinstance(want, dict) and ("all" in want or "any" in want):
        k = "all" if "all" in want else "any"
        if k not in got or len(got[k]) != len(want[k]):
            return False
        left = list(got[k])
        for w in want[k]:
            hit = next((g for g in left if same(g, w)), None)
            if hit is None:
                return False
            left.remove(hit)
        return True
    if isinstance(want, dict) and "not" in want:
        return "not" in got and same(got["not"], want["not"])
    if "fact" not in got:
        return False
    fact_ok = (not known_fact(got["fact"])) if want["fact"] == "UNDEFINED" else got["fact"] == want["fact"]
    val_ok = want["op"] == "is_missing" or (got.get("value") == want["value"] and type(got.get("value")) is type(want["value"]))
    return fact_ok and got["op"] == want["op"] and val_ok


def empty_group(c):
    if "all" in c or "any" in c:
        kids = c.get("all", c.get("any"))
        return not kids or any(empty_group(k) for k in kids)
    return empty_group(c["not"]) if "not" in c else False


fails = 0
for name, text, when, dec, reason, freeze, stop in CASES:
    try:
        got = compile_text(text)
    except Exception as e:  # noqa: BLE001
        got = {"error": repr(e)}
    ok = ("when" in got and same(got["when"], when) and (got["decision"], got["reason"], got["freeze"], got["stop"]) == (dec, reason, freeze, stop))
    fails += not ok
    print(("PASS " if ok else "FAIL ") + name)
    if not ok:
        print("   got :", json.dumps(got))
        print("   want:", json.dumps(when), dec, reason, freeze, stop)

# A rule the parser cannot read must raise, never come back as an always-true empty group.
for junk in ["Decline it as mule activity and don't check any further rules.", "Hold it as a social engineering scam if the moon is full."]:
    try:
        c = compile_text(junk)
        bad = empty_group(c["when"])
    except Exception:  # noqa: BLE001
        bad = False
    fails += bad
    print(("FAIL " if bad else "PASS ") + f"no always-true rule from: {junk[:50]}…")
print("ALL PASS" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
