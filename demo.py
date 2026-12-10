"""Console helpers: compile one rule, replay one night, read a demo night. Not used by the grader.

A replay runs the night through the real /decide route in-process, in a single
HTTP request, so it works the same on one server or on serverless hosting.
Demo nights use session ids that start with "demo-", never a grader's id.
"""
import asyncio
import copy
import json
import time
import uuid
from datetime import datetime
from pathlib import Path

import httpx

from compiler import compile_ruleset, compile_text, leaf_facts
from engine import MONEY_OUT, eval_leaf, getpath

NIGHT0 = Path(__file__).resolve().parent / "data" / "night0.json"
PRACTICE = Path(__file__).resolve().parent / "data" / "practice_night.json"
GRADED = ["decision", "reason_codes", "matched_rules", "actions", "balance_after", "error"]
OPS = {"eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "contains_any", "is_missing"}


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


def schema_problems(rule):
    """The compiled rule must have the shape of Rule Language 1.3."""
    out = []
    if rule.get("decision") not in ("APPROVE", "HOLD", "DECLINE"):
        out.append("decision is not APPROVE, HOLD or DECLINE")
    if not isinstance(rule.get("reason"), str):
        out.append("reason is missing")

    def walk(c, depth):
        if depth > 5:
            out.append("nested deeper than 5 levels")
            return
        if "all" in c or "any" in c:
            for k in c.get("all", c.get("any", [])):
                walk(k, depth + 1)
        elif "not" in c:
            walk(c["not"], depth + 1)
        elif c.get("op") not in OPS or not isinstance(c.get("fact"), str):
            out.append(f"bad leaf {json.dumps(c)}")
        elif c["op"] in ("in", "not_in", "contains_any") and not isinstance(c.get("value"), list):
            out.append(f"{c['op']} needs a list")
    walk(rule.get("when", {}), 1)
    return out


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


def _trace(cond, get):
    if "all" in cond or "any" in cond:
        key = "all" if "all" in cond else "any"
        kids = [_trace(c, get) for c in cond[key]]
        res = all(k["result"] for k in kids) if key == "all" else any(k["result"] for k in kids)
        return {key: kids, "result": res}
    if "not" in cond:
        kid = _trace(cond["not"], get)
        return {"not": kid, "result": not kid["result"]}
    v = get(cond.get("fact"))
    return {**cond, "seen": v, "result": bool(eval_leaf(cond.get("op"), v, cond.get("value")))}


def evaluate(rule, values):
    """Evaluate a compiled rule's condition with the engine's own leaf test, leaf by leaf."""
    if not isinstance(rule, dict) or not isinstance(rule.get("when"), dict) or not isinstance(values, dict):
        return {"ok": False, "error": 'Send {"rule": {...}, "values": {...}}.'}
    tree = _trace(rule["when"], values.get)
    return {"ok": True, "fires": tree["result"], "tree": tree}


def _rules_trace(compiled, ev, facts):
    """How each rule of the ruleset in force judged this event, using the values the engine reported."""
    def get(name):
        if isinstance(name, str) and name.startswith("event."):
            return getpath(ev, name[6:])
        return (facts or {}).get(name)
    out, stopped = [], False
    for r in compiled.rules:
        t = _trace(r["when"], get)
        out.append({"id": r["id"], "priority": r["priority"], "text": r.get("text"), "decision": r["decision"],
                    "reason": r["reason"], "freeze": r["freeze"], "stop": r["stop"],
                    "reached": not stopped, "matched": (not stopped) and t["result"], "tree": t})
        if not stopped and t["result"] and r["stop"]:
            stopped = True
    return out


def _with_text(compiled, ruleset):
    texts = {r.get("id"): r.get("text") for r in ruleset.get("rules", []) if isinstance(r, dict)}
    for r in compiled.rules:
        r["text"] = texts.get(r["id"])
    return compiled


async def replay(night=None):
    from app import app  # late import: app imports this module
    night = copy.deepcopy(night) if night else json.loads(NIGHT0.read_text())
    sid = f"demo-{uuid.uuid4().hex[:8]}"
    deliveries = night["deliveries"]
    for d in deliveries:
        d["event"]["session_id"] = sid
    rows, arrival = [], 0
    t0 = time.perf_counter()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://demo", timeout=10) as c:
        i = 0
        while i < len(deliveries):
            d = deliveries[i]
            if d.get("wave", "seq") == "seq":
                group, i = [d], i + 1
            else:
                group = []
                while i < len(deliveries) and deliveries[i].get("wave") == d["wave"] and deliveries[i].get("block") == d.get("block"):
                    group.append(deliveries[i])
                    i += 1
                order = next((w["order"] for w in night.get("waves", []) if w.get("kind") == d["wave"]), [])
                pos = {s: k for k, s in enumerate(order)}
                group.sort(key=lambda g: pos.get(g["event"].get("seq"), 99))

            async def send(g, delay):
                await asyncio.sleep(delay)
                sent = time.perf_counter()
                r = await c.post("/decide", json=g["event"])
                return g, r, ((sent - t0) * 1000, (time.perf_counter() - t0) * 1000)

            arrivals = list(range(arrival + 1, arrival + 1 + len(group)))
            arrival += len(group)
            results = await asyncio.gather(*(send(g, k * 0.03) for k, g in enumerate(group)))
            for (g, r, (sent, done)), arr in zip(results, arrivals):
                got = r.json()
                ev = g["event"]
                has_expected = "body" in g
                problems = check(g.get("status"), g["body"], r.status_code, got) if has_expected else []
                rows.append({"arrival": arr, "seq": ev.get("seq"), "type": ev.get("type"), "wave": g.get("wave", "seq"),
                             "status": r.status_code, "response": got, "event": ev,
                             "expected": {"status": g.get("status"), "body": g["body"]} if has_expected else None,
                             "match": (not problems) if has_expected else None, "problems": problems,
                             "amount": ev.get("amount"), "ts": ev.get("ts"), "account_id": ev.get("account_id"),
                             "sent_ms": round(sent, 1), "answered_ms": round(done, 1),
                             "latency_ms": round(done - sent, 1)})

    # the ruleset in force for each event, walked in seq order as the engine did
    compiled, by_seq = None, {}
    for r in sorted(rows, key=lambda x: (x["seq"] if isinstance(x["seq"], int) else 0, x["arrival"])):
        ev = r["event"]
        if r["status"] == 200 and ev.get("type") in ("SESSION_START", "RULES_UPDATE"):
            rs = ev["config"]["rules"] if ev["type"] == "SESSION_START" else ev["rules"]
            try:
                compiled = _with_text(compile_ruleset(rs), rs)
            except Exception:  # noqa: BLE001
                pass
        if r["status"] == 200 and "facts" in r["response"] and compiled is not None:
            by_seq.setdefault(r["seq"], _rules_trace(compiled, ev, r["response"].get("facts")))
    for r in rows:
        r["rules"] = by_seq.get(r["seq"], [])

    from app import NIGHTS
    for old in [k for k in NIGHTS if k.startswith("demo-")][:-20]:   # keep the 20 newest demo nights
        NIGHTS.pop(old, None)
    first = deliveries[0]["event"].get("config", {}) if deliveries else {}
    config = {k: first.get(k) for k in ("night_start", "night_end", "hold_capacity_per_hour", "gap_timeout_ms", "accounts")}
    passed = sum(1 for r in rows if r["match"])
    graded = sum(1 for r in rows if r["match"] is not None)
    return {"night": night.get("night"), "session_id": sid, "rows": rows, "passed": passed, "total": graded,
            "config": config, "snapshot": snapshot(NIGHTS[sid]) if sid in NIGHTS else None}


def snapshot(n):
    rs = n.ruleset
    hours = {}
    for key, used in sorted(n.cap_used.items()):
        start = datetime.strptime(key, "%Y-%m-%dT%H")
        hours[key] = {"label": f"{start:%H}:00–{(start.hour + 1) % 24:02d}:00", "used": used, "capacity": n.capacity}
    return {
        "balances": dict(n.avail),
        "frozen": sorted(n.frozen),
        "open_holds": [{"seq": s, "account": m["account"], "amount": m["amount"]}
                       for s, m in sorted(n.money.items()) if m.get("open")],
        "hold_capacity_per_hour": n.capacity,
        "capacity_used": hours,
        "ruleset": None if rs is None else {
            "default": rs.default, "facts": rs.facts,
            "rules": [{k: r.get(k) for k in ("id", "priority", "when", "decision", "reason", "freeze", "stop")} for r in rs.rules]},
        "next_seq": n.next_seq,
        "waiting": sorted(n.pending),
        "answered": len(n.responses),
    }


def try_rule(n, rule, seq):
    """Judge a new rule against a stored event of a demo night. Read-only: the night is left as it was."""
    ev = next((e for e in n.history if e.get("seq") == seq), None)
    if ev is None:
        return {"ok": False, "error": f"seq {seq} is not in this night."}
    stored = n.responses.get(seq)
    facts = (stored[1].get("facts") or {}) if stored else {}
    saved = n.history
    n.history = [e for e in saved if e.get("seq", 0) < seq]     # the history the engine saw for this event
    try:
        get = n.fact_getter(ev)

        def value(name):
            return facts[name] if name in facts else get(name)
        tree = _trace(rule["when"], value)
    finally:
        n.history = saved
    fires = tree["result"]
    return {"ok": True, "seq": seq, "type": ev.get("type"), "matched": fires, "tree": tree,
            "would": {"decision": rule["decision"], "reason": rule["reason"], "freeze": rule["freeze"],
                      "stop": rule["stop"]} if fires else None}


TRY_ID = "TRY-NEW"


def _with_rule(night, text, placement):
    """A copy of the night whose every ruleset also holds the new rule. Expected answers are dropped."""
    trial = copy.deepcopy(night)
    for d in trial["deliveries"]:
        d.pop("body", None)
        d.pop("status", None)
        ev = d.get("event") or {}
        rs = ((ev.get("config") or {}).get("rules") if ev.get("type") == "SESSION_START"
              else ev.get("rules") if ev.get("type") == "RULES_UPDATE" else None)
        if not isinstance(rs, dict) or not isinstance(rs.get("rules"), list):
            continue
        prios = [r.get("priority") for r in rs["rules"] if isinstance(r, dict) and isinstance(r.get("priority"), int)]
        if placement == "first":
            p = min(prios) - 1 if prios else 0
        else:
            p = max(prios) + 1 if prios else 0
        rs["rules"].append({"id": TRY_ID, "priority": p, "enabled": True, "text": text})
    return trial


def _outcome(row):
    b = row["response"] if row else {}
    return {"status": row["status"] if row else None, "decision": b.get("decision"), "reason_codes": b.get("reason_codes"),
            "matched_rules": b.get("matched_rules"), "actions": b.get("actions"), "balance_after": b.get("balance_after"),
            "error": b.get("error")}


async def backtest(night, text, placement="last"):
    """Run the night twice through the real /decide route: as it is, and with the new rule added to
    every ruleset. Both runs use fresh demo sessions; nothing is estimated, every answer is the engine's."""
    c = compile_one(text)
    if not c["ok"]:
        return c
    base_night = copy.deepcopy(night) if night else json.loads(NIGHT0.read_text())
    placement = "first" if placement == "first" else "last"
    t0 = time.perf_counter()
    base, trial = await asyncio.gather(replay(base_night), replay(_with_rule(base_night, text, placement)))
    took_ms = round((time.perf_counter() - t0) * 1000, 1)

    def first_answer(rows):
        out = {}
        for r in sorted(rows, key=lambda x: x["arrival"]):
            if isinstance(r["seq"], int) and r["seq"] not in out:
                out[r["seq"]] = r
        return out
    b_rows, t_rows = first_answer(base["rows"]), first_answer(trial["rows"])
    events = []
    for seq in sorted(b_rows):
        br = b_rows[seq]
        if br["type"] not in MONEY_OUT:
            continue
        tr = t_rows.get(seq)
        before, after = _outcome(br), _outcome(tr)
        mine = next((x for x in (tr or {}).get("rules", []) if x["id"] == TRY_ID), None)
        codes = before["reason_codes"] or []
        if br["status"] != 200:
            judged = "rejected"
        elif "ACCOUNT_FROZEN" in codes and not before["matched_rules"]:
            judged = "frozen"
        elif "INSUFFICIENT_FUNDS" in codes and not before["matched_rules"]:
            judged = "no_funds"
        else:
            judged = "judged"
        fired = TRY_ID in (after["matched_rules"] or [])
        changed = {k: (before[k], after[k]) for k in ("status", "decision", "reason_codes", "actions", "balance_after")
                   if before[k] != after[k]}
        events.append({"seq": seq, "type": br["type"], "ts": br["ts"], "amount": br["amount"],
                       "account_id": br["account_id"], "payee": ((br["event"].get("counterparty") or {}).get("name")),
                       "before": before, "after": after, "fired": fired, "changed": bool(changed),
                       "changed_fields": sorted(changed), "judged": judged,
                       "trace": mine["tree"] if mine and judged == "judged" else None,
                       "reached": bool(mine and mine["reached"])})
    sev = {"APPROVE": 0, "HOLD": 1, "DECLINE": 2}
    stricter = [e for e in events if sev.get(e["after"]["decision"], -1) > sev.get(e["before"]["decision"], -1)]
    looser = [e for e in events if sev.get(e["after"]["decision"], -1) < sev.get(e["before"]["decision"], -1)]
    return {"ok": True, "rule": c["rule"], "facts_read": c["facts_read"], "rule_id": TRY_ID, "placement": placement,
            "night": base.get("night"), "sessions": [base["session_id"], trial["session_id"]], "took_ms": took_ms,
            "baseline": {"passed": base["passed"], "total": base["total"]},
            "summary": {"payments": len(events), "judged": sum(1 for e in events if e["judged"] == "judged"),
                        "fired": sum(1 for e in events if e["fired"]), "changed": sum(1 for e in events if e["changed"]),
                        "stricter": len(stricter), "stricter_taka": sum(e["amount"] or 0 for e in stricter),
                        "looser": len(looser), "looser_taka": sum(e["amount"] or 0 for e in looser),
                        "new_freezes": sum(1 for e in events if (e["after"]["actions"] or []) and not (e["before"]["actions"] or []))},
            "balances": {"before": (base.get("snapshot") or {}).get("balances"), "after": (trial.get("snapshot") or {}).get("balances")},
            "events": events}
