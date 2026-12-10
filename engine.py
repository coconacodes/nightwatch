"""Night Watch engine: validation, bank state, features, rule evaluation.

Everything here is synchronous and deterministic. app.py decides *when* an
event is processed (seq order); this module decides *what* the answer is.
"""
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone

DHAKA = timezone(timedelta(hours=6))

MONEY_IN = {"SALARY_CREDIT", "REMITTANCE_IN"}
MONEY_OUT = {"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"}
MONEY = MONEY_IN | MONEY_OUT
OUT4 = MONEY_OUT

SEGMENTS = {"STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "EXPAT_FAMILY", "GENERAL"}
AGE_BANDS = {"18-25", "26-35", "36-45", "46-59", "60+"}
RAILS = {"NPSB", "BEFTN", "RTGS", "INTERNAL"}
SEVERITY = {"APPROVE": 0, "HOLD": 1, "DECLINE": 2}

ACK = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}


class Invalid(Exception):
    """An event we must reject with an HTTP error."""

    def __init__(self, status, code):
        super().__init__(code)
        self.status = status
        self.code = code


# ---------------------------------------------------------------- validation

def is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def is_str(v):
    return isinstance(v, str)


TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(Z|[+-]\d{2}:\d{2})$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse_ts(v):
    """Timestamp string -> epoch seconds (int), or None if malformed."""
    if not isinstance(v, str) or not TS_RE.match(v):
        return None
    try:
        return int(datetime.fromisoformat(v.replace("Z", "+00:00")).timestamp())
    except ValueError:
        return None


def is_ts(v):
    return parse_ts(v) is not None


def is_date_or_null(v):
    if v is None:
        return True
    if not isinstance(v, str) or not DATE_RE.match(v):
        return False
    try:
        datetime.strptime(v, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def nonneg_int(v):
    return is_int(v) and v >= 0


def pos_int(v):
    return is_int(v) and v > 0


def one_of(*vals):
    return lambda v: v in vals


CUSTOMER = {
    "id": is_str,
    "segment": lambda v: v in SEGMENTS,
    "age_band": lambda v: v in AGE_BANDS,
    "account_age_days": nonneg_int,
    "last_active_days": nonneg_int,
    "avg_monthly_out": nonneg_int,
    "home_geo": is_str,
}
COUNTERPARTY = {"account_id": is_str, "bank": is_str, "name": is_str,
                "first_seen": ("nullable", is_date_or_null)}
BENEFICIARY = {"account_id": is_str, "bank": is_str, "name": is_str}
MERCHANT = {"id": is_str, "category": is_str, "country": is_str}


def is_rules(v):
    return isinstance(v, dict) and isinstance(v.get("rules"), list) and isinstance(v.get("default"), dict)


def is_accounts(v):
    if not isinstance(v, list):
        return False
    for a in v:
        if not isinstance(a, dict) or not is_str(a.get("account_id")) or not is_int(a.get("balance")):
            return False
    return True


CONFIG = {
    "night_start": is_ts,
    "night_end": is_ts,
    "hold_capacity_per_hour": nonneg_int,
    "gap_timeout_ms": nonneg_int,
    "accounts": is_accounts,
    "rules": is_rules,
}

SPECS = {
    "ANALYST_VERDICT": {"ref_seq": pos_int, "verdict": one_of("FRAUD", "LEGIT")},
    "BENEFICIARY_ADD": {"customer": CUSTOMER, "beneficiary": BENEFICIARY},
    "BILL_PAY": {"customer": CUSTOMER, "account_id": is_str, "amount": pos_int, "biller_category": is_str},
    "CARD_TXN": {"customer": CUSTOMER, "account_id": is_str, "amount": pos_int, "card_id": is_str,
                 "merchant": MERCHANT, "entry_mode": one_of("ONLINE", "POS")},
    "DEVICE_CHANGE": {"customer": CUSTOMER, "old_device_id": is_str, "new_device_id": is_str},
    "LOGIN": {"customer": CUSTOMER, "device_id": is_str, "geo": is_str,
              "success": lambda v: isinstance(v, bool)},
    "MFS_CASHOUT": {"customer": CUSTOMER, "account_id": is_str, "amount": pos_int, "agent_id": is_str,
                    "geo": is_str, "memo": ("optional", is_str)},
    "PASSWORD_RESET": {"customer": CUSTOMER, "device_id": is_str, "method": is_str},
    "REMITTANCE_IN": {"customer": CUSTOMER, "account_id": is_str, "amount": pos_int, "source_country": is_str},
    "RULES_UPDATE": {"rules": is_rules},
    "SALARY_CREDIT": {"customer": CUSTOMER, "account_id": is_str, "amount": pos_int, "source": is_str},
    "SESSION_END": {},
    "SESSION_START": {"config": CONFIG},
    "SIM_SWAP": {"customer": CUSTOMER},
    "TRANSFER": {"customer": CUSTOMER, "account_id": is_str, "amount": pos_int, "rail": lambda v: v in RAILS,
                 "device_id": is_str, "geo": is_str, "counterparty": COUNTERPARTY, "memo": ("optional", is_str)},
}

ENVELOPE = {"session_id": is_str, "seq": pos_int, "type": is_str, "ts": is_ts, "received_at": is_ts}


def check_fields(obj, spec):
    """Raise Invalid for the first missing or bad field. Missing beats invalid."""
    # pass 1: missing
    for name, rule in spec.items():
        if isinstance(rule, tuple):
            kind = rule[0]
            if kind == "nullable" and name not in obj:
                raise Invalid(400, "MISSING_FIELD")
            continue
        if obj.get(name) is None:
            raise Invalid(400, "MISSING_FIELD")
        if isinstance(rule, dict):
            if not isinstance(obj[name], dict):
                raise Invalid(400, "INVALID_FIELD")
            check_missing_only(obj[name], rule)
    # pass 2: invalid
    for name, rule in spec.items():
        v = obj.get(name)
        if isinstance(rule, tuple):
            kind, fn = rule
            if v is None:
                continue
            if not fn(v):
                raise Invalid(400, "INVALID_FIELD")
        elif isinstance(rule, dict):
            check_fields(v, rule)
        elif not rule(v):
            raise Invalid(400, "INVALID_FIELD")


def check_missing_only(obj, spec):
    for name, rule in spec.items():
        if isinstance(rule, tuple):
            if rule[0] == "nullable" and name not in obj:
                raise Invalid(400, "MISSING_FIELD")
            continue
        if obj.get(name) is None:
            raise Invalid(400, "MISSING_FIELD")
        if isinstance(rule, dict) and isinstance(obj[name], dict):
            check_missing_only(obj[name], rule)


def validate_event(ev):
    """Stateless validation (no session needed). Raises Invalid."""
    if not isinstance(ev, dict):
        raise Invalid(400, "MALFORMED_JSON")
    for name in ENVELOPE:
        if ev.get(name) is None:
            raise Invalid(400, "MISSING_FIELD")
    if not is_str(ev["type"]):
        raise Invalid(400, "INVALID_FIELD")
    if ev["type"] not in SPECS:
        raise Invalid(400, "UNKNOWN_TYPE")
    for name, fn in ENVELOPE.items():
        if not fn(ev[name]):
            raise Invalid(400, "INVALID_FIELD")
    check_fields(ev, SPECS[ev["type"]])


def fingerprint(ev):
    """Payload identity for duplicate detection. received_at is network noise."""
    body = {k: v for k, v in ev.items() if k != "received_at"}
    return json.dumps(body, sort_keys=True, separators=(",", ":"))


# ---------------------------------------------------------------- helpers

MISSING = None


def getpath(obj, path):
    cur = obj
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def kind_of(v):
    if isinstance(v, bool):
        return "bool"
    if is_int(v):
        return "num"
    if isinstance(v, float):
        return "num"
    if isinstance(v, str):
        return "str"
    if v is None:
        return "null"
    return "other"


def same(a, b):
    return kind_of(a) == kind_of(b) and a == b


def norm_text(s):
    return unicodedata.normalize("NFC", s).lower()


def eval_leaf(op, val, ref):
    """Rule Language 1.4. val is the fact (None = missing), ref the rule's value."""
    if op == "is_missing":
        return val is None
    if val is None:
        return False
    if op in ("eq", "neq"):
        if kind_of(val) != kind_of(ref) or kind_of(val) == "other":
            return False
        return (val == ref) if op == "eq" else (val != ref)
    if op in ("gt", "gte", "lt", "lte"):
        if kind_of(val) != "num" or kind_of(ref) != "num":
            return False
        return {"gt": val > ref, "gte": val >= ref, "lt": val < ref, "lte": val <= ref}[op]
    if op in ("in", "not_in"):
        if not isinstance(ref, list) or kind_of(val) == "other":
            return False
        hit = any(same(val, e) for e in ref)
        return hit if op == "in" else not hit
    if op == "contains_any":
        if not isinstance(val, str) or not isinstance(ref, list):
            return False
        hay = norm_text(val)
        return any(isinstance(e, str) and norm_text(e) in hay for e in ref)
    return False


def eval_cond(cond, get):
    if "all" in cond:
        return all(eval_cond(c, get) for c in cond["all"])
    if "any" in cond:
        return any(eval_cond(c, get) for c in cond["any"])
    if "not" in cond:
        return not eval_cond(cond["not"], get)
    return eval_leaf(cond.get("op"), get(cond.get("fact")), cond.get("value"))


def facts_read(cond, out):
    if "all" in cond or "any" in cond:
        for c in cond.get("all", cond.get("any", [])):
            facts_read(c, out)
    elif "not" in cond:
        facts_read(cond["not"], out)
    elif "fact" in cond:
        out.append(cond["fact"])
    return out


# ---------------------------------------------------------------- features

def F(types, key, kind, window=None, inc=False, filt=None, val=None):
    return {"types": set(types), "key": key, "kind": kind, "window": window, "inc": inc,
            "filt": filt, "val": val}


def failed(e):
    return e.get("success") is False


def succeeded(e):
    return e.get("success") is True


FEATURES = {
    "f.agents_90m": F(["MFS_CASHOUT"], "account_id", "distinct", 90, True, val="agent_id"),
    "f.bills_20m": F(["BILL_PAY"], "account_id", "count", 20),
    "f.card_30m": F(["CARD_TXN"], "card_id", "count", 30),
    "f.card_cnt_5m": F(["CARD_TXN"], "card_id", "count", 5),
    "f.card_count_10m": F(["CARD_TXN"], "card_id", "count", 10),
    "f.card_max_120m": F(["CARD_TXN"], "card_id", "max", 120, True),
    "f.card_max_30m": F(["CARD_TXN"], "card_id", "max", 30),
    "f.card_txn_15m": F(["CARD_TXN"], "card_id", "count", 15),
    "f.cash_count_60m": F(["MFS_CASHOUT"], "customer.id", "count", 60),
    "f.cash_max_45m": F(["MFS_CASHOUT"], "account_id", "max", 45),
    "f.cashouts_10m": F(["MFS_CASHOUT"], "account_id", "count", 10),
    "f.cp_senders_30m": F(["TRANSFER"], "counterparty.account_id", "distinct", 30, True, val="account_id"),
    "f.cust_amt_60m": F(["TRANSFER", "LOGIN"], "customer.id", "sum", 60),
    "f.dev_big_60m": F(["TRANSFER", "MFS_CASHOUT"], "device_id", "count", 60,
                       filt=lambda e: is_int(e.get("amount")) and e["amount"] >= 10000),
    "f.dev_fail_30m": F(["LOGIN"], "device_id", "count", 30, filt=failed),
    "f.dev_people_60m": F(["LOGIN", "TRANSFER"], "device_id", "distinct", 60, val="customer.id"),
    "f.devices_60m": F(["LOGIN"], "customer.id", "distinct", 60, val="device_id"),
    "f.failed_25m": F(["LOGIN"], "customer.id", "count", 25, filt=failed),
    "f.last_memo": F(["TRANSFER"], "account_id", "latest", val="memo"),
    "f.last_out_memo": F(["TRANSFER", "MFS_CASHOUT"], "account_id", "latest", val="memo"),
    "f.last_reset_method": F(["PASSWORD_RESET"], "customer.id", "latest", val="method"),
    "f.mins_since_device_change": F(["DEVICE_CHANGE"], "customer.id", "mins_since"),
    "f.mins_since_fail": F(["LOGIN"], "customer.id", "mins_since", filt=failed),
    "f.mins_since_login": F(["LOGIN"], "customer.id", "mins_since", filt=succeeded),
    "f.mins_since_out": F(OUT4, "account_id", "mins_since"),
    "f.mins_since_reset": F(["PASSWORD_RESET"], "customer.id", "mins_since"),
    "f.mins_since_sim_swap": F(["SIM_SWAP"], "customer.id", "mins_since"),
    "f.new_device": F(["DEVICE_CHANGE"], "customer.id", "latest", val="new_device_id"),
    "f.out_cnt_60m": F(OUT4, "account_id", "count", 60),
    "f.out_new_sum_90m": F(["TRANSFER"], "account_id", "sum", 90,
                           filt=lambda e: getpath(e, "counterparty.first_seen") is None),
    "f.out_sum_30m_inc": F(OUT4, "account_id", "sum", 30, True),
    "f.payers_60m": F(["TRANSFER"], "counterparty.account_id", "distinct", 60, val="account_id"),
    "f.senders_15m": F(["TRANSFER"], "counterparty.account_id", "distinct", 15, True, val="account_id"),
    "f.senders_to_cp_60m": F(["TRANSFER"], "counterparty.account_id", "distinct", 60, True, val="account_id"),
    "f.small_card_10m": F(["CARD_TXN"], "card_id", "count", 10,
                          filt=lambda e: is_int(e.get("amount")) and e["amount"] <= 100),
    "f.tr_max_60m": F(["TRANSFER"], "account_id", "max", 60),
}
for _n in (20, 30, 45, 60):
    FEATURES[f"f.failed_logins_{_n}m"] = F(["LOGIN"], "customer.id", "count", _n, filt=failed)
for _n in (10, 15, 20, 25, 30):
    FEATURES[f"f.out_count_{_n}m"] = F(OUT4, "account_id", "count", _n)
for _n in (15, 30, 60, 90):
    FEATURES[f"f.out_sum_{_n}m"] = F(OUT4, "account_id", "sum", _n)

BUILTINS = {"account.balance", "txn.hour", "txn.geo_is_home", "txn.amount_pct_of_monthly_avg",
            "counterparty.is_new", "counterparty.first_seen_days", "counterparty.confirmed_fraud",
            "counterparty.mins_since_beneficiary_add"}


def known_fact(name):
    return name in FEATURES or name in BUILTINS or name.startswith("event.")


def compute_feature(spec, ev, t, history):
    kv = getpath(ev, spec["key"])
    if kv is None:
        return None
    types, filt, window = spec["types"], spec["filt"], spec["window"]
    cands = []
    for h in history:
        if h["type"] not in types or not same(getpath(h, spec["key"]), kv):
            continue
        if filt and not filt(h):
            continue
        if window is not None and not (t - window * 60 <= h["_t"] <= t):
            continue
        cands.append(h)
    if spec["inc"] and ev["type"] in types and (not filt or filt(ev)):
        cands.append(ev)
    kind = spec["kind"]
    if kind == "count":
        return len(cands)
    if kind == "sum":
        return sum(h["amount"] for h in cands if is_int(h.get("amount")))
    if kind == "max":
        amts = [h["amount"] for h in cands if is_int(h.get("amount"))]
        return max(amts) if amts else None
    if kind == "distinct":
        vals = {(kind_of(v), v) for v in (getpath(h, spec["val"]) for h in cands)
                if v is not None and kind_of(v) != "other"}
        return len(vals)
    if kind == "mins_since":
        if not cands:
            return None
        return (t - cands[-1]["_t"]) // 60
    if kind == "latest":
        if not cands:
            return None
        return getpath(cands[-1], spec["val"])
    return None


# ---------------------------------------------------------------- the night

class Night:
    """All state of one session_id."""

    def __init__(self, config, compiled):
        self.config = config
        self.gap_timeout_ms = config.get("gap_timeout_ms", 1500)
        self.capacity = config.get("hold_capacity_per_hour", 0)
        self.avail = {}
        for a in config["accounts"]:
            self.avail[a["account_id"]] = a["balance"]
        self.frozen = set()
        self.cap_used = {}          # "YYYY-MM-DDTHH" (Dhaka) -> holds used
        self.money = {}             # seq -> record of processed money-out events
        self.confirmed_fraud = set()
        self.history = []           # processed valid events, seq order
        self.ruleset = compiled     # compiler.Compiled or None
        # ordering / idempotency (used by app.py)
        self.responses = {}         # seq -> (status, body, fingerprint)
        self.pending = {}           # seq -> (fingerprint, event, future)
        self.next_seq = 1
        self.gap_handle = None

    # ---- facts
    def fact_getter(self, ev):
        cache = {}
        t = ev["_t"]

        def get(name):
            if name in cache:
                return cache[name]
            cache[name] = v = self._fact(name, ev, t)
            return v
        return get

    def _fact(self, name, ev, t):
        if not isinstance(name, str):
            return None
        if name.startswith("event."):
            if name.endswith("._t"):
                return None
            return getpath(ev, name[6:])
        if name in FEATURES:
            return compute_feature(FEATURES[name], ev, t, self.history)
        typ = ev["type"]
        out = typ in MONEY_OUT
        if name == "account.balance":
            return self.avail.get(ev.get("account_id")) if out else None
        if name == "txn.hour":
            return datetime.fromtimestamp(t, DHAKA).hour if out else None
        if name == "txn.geo_is_home":
            if not out or ev.get("geo") is None:
                return None
            return ev["geo"] == getpath(ev, "customer.home_geo")
        if name == "txn.amount_pct_of_monthly_avg":
            if not out:
                return None
            return ev["amount"] * 100 // max(1, getpath(ev, "customer.avg_monthly_out") or 0)
        if typ != "TRANSFER":
            return None
        cp = ev.get("counterparty") or {}
        if name == "counterparty.is_new":
            return cp.get("first_seen") is None
        if name == "counterparty.first_seen_days":
            fs = cp.get("first_seen")
            if fs is None:
                return None
            d0 = datetime.strptime(fs, "%Y-%m-%d").date()
            return (datetime.fromtimestamp(t, DHAKA).date() - d0).days
        if name == "counterparty.confirmed_fraud":
            return cp.get("account_id") in self.confirmed_fraud
        if name == "counterparty.mins_since_beneficiary_add":
            cust = getpath(ev, "customer.id")
            last = None
            for h in self.history:
                if (h["type"] == "BENEFICIARY_ADD" and same(getpath(h, "customer.id"), cust)
                        and same(getpath(h, "beneficiary.account_id"), cp.get("account_id"))):
                    last = h
            return None if last is None else (t - last["_t"]) // 60
        return None

    # ---- processing (called in seq order)
    def process(self, ev):
        typ = ev["type"]
        try:
            if typ == "RULES_UPDATE":
                return self._rules_update(ev)
            if typ == "ANALYST_VERDICT":
                self._verdict(ev)
                return 200, dict(ACK)
            if typ in MONEY_IN:
                return self._money_in(ev)
            if typ in MONEY_OUT:
                return self._money_out(ev)
            return 200, dict(ACK)
        finally:
            self.history.append(ev)

    def _rules_update(self, ev):
        from compiler import compile_ruleset, CompileError
        try:
            self.ruleset = compile_ruleset(ev["rules"])
        except CompileError:
            return 422, {"error": "COMPILATION_FAILED"}
        return 200, dict(ACK)

    def _verdict(self, ev):
        rec = self.money.get(ev["ref_seq"])
        if rec is None or ev["ref_seq"] >= ev["seq"]:
            return
        if rec["decision"] == "HOLD" and rec["open"]:
            rec["open"] = False
            if ev["verdict"] == "FRAUD":
                self.avail[rec["account"]] += rec["amount"]          # released
            elif rec["internal_to"] in self.avail:
                self.avail[rec["internal_to"]] += rec["amount"]      # captured, credit payee
        if ev["verdict"] == "FRAUD" and rec["type"] == "TRANSFER" and rec["cp"] is not None:
            self.confirmed_fraud.add(rec["cp"])

    def _money_in(self, ev):
        acct = ev["account_id"]
        self.avail[acct] += ev["amount"]
        body = {"decision": "APPROVE", "reason_codes": ["NONE"], "matched_rules": [], "actions": [],
                "balance_after": self.avail[acct],
                "explanation": f"APPROVE: {ev['type']} of {ev['amount']} Taka credited; money coming in is never checked by rules."}
        return 200, body

    def _money_out(self, ev):
        acct, amt = ev["account_id"], ev["amount"]
        cp = getpath(ev, "counterparty.account_id") if ev["type"] == "TRANSFER" else None
        internal_to = cp if ev["type"] == "TRANSFER" and ev.get("rail") == "INTERNAL" else None
        rec = {"type": ev["type"], "account": acct, "amount": amt, "cp": cp, "internal_to": internal_to,
               "decision": "DECLINE", "open": False}
        self.money[ev["seq"]] = rec

        if acct in self.frozen:
            return 200, self._body("DECLINE", ["ACCOUNT_FROZEN"], [], [], acct, None,
                                   f"DECLINE: account {acct} is frozen.")
        if self.avail[acct] < amt:
            return 200, self._body("DECLINE", ["INSUFFICIENT_FUNDS"], [], [], acct, None,
                                   f"DECLINE: available balance {self.avail[acct]} is lower than {amt}.")

        # step 4: rule engine
        get = self.fact_getter(ev)
        rs = self.ruleset
        matched = []
        if rs is not None:
            for rule in rs.rules:
                if eval_cond(rule["when"], get):
                    matched.append(rule)
                    if rule["stop"]:
                        break
        if matched:
            decision = max((r["decision"] for r in matched), key=lambda d: SEVERITY[d])
            reasons = []
            for r in matched:
                if r["reason"] not in reasons:
                    reasons.append(r["reason"])
            if len(reasons) > 1 and "NONE" in reasons:
                reasons.remove("NONE")
        else:
            default = rs.default if rs is not None else {"decision": "APPROVE", "reason": "NONE"}
            decision = default.get("decision", "APPROVE")
            reasons = [default.get("reason", "NONE")]
        matched_ids = [r["id"] for r in matched]
        facts = {}
        if rs is not None:
            for name in rs.facts:
                facts[name] = get(name) if known_fact(name) else None

        # step 5: hold capacity
        hour_key = datetime.fromtimestamp(ev["_t"], DHAKA).strftime("%Y-%m-%dT%H")
        capped = False
        if decision == "HOLD":
            if self.cap_used.get(hour_key, 0) >= self.capacity:
                decision, reasons, capped = "APPROVE", ["HOLD_CAPACITY_EXCEEDED"], True
        # step 6: freeze
        actions = []
        if decision == "DECLINE" and any(r["decision"] == "DECLINE" and r["freeze"] for r in matched):
            actions = [{"type": "FREEZE", "account_id": acct}]
            self.frozen.add(acct)
        # step 7: money effect
        if decision == "APPROVE":
            self.avail[acct] -= amt
            if internal_to in self.avail:
                self.avail[internal_to] += amt
        elif decision == "HOLD":
            self.avail[acct] -= amt
            self.cap_used[hour_key] = self.cap_used.get(hour_key, 0) + 1
            rec["open"] = True
        rec["decision"] = decision

        why = (f"{decision} by {', '.join(matched_ids)}" if matched_ids else f"{decision} by default")
        why += f" ({', '.join(reasons)})"
        if capped:
            why += "; analyst capacity for this hour was used up, so the hold became an approval"
        if facts:
            why += "; facts: " + ", ".join(f"{k}={json.dumps(v)}" for k, v in facts.items())
        return 200, self._body(decision, reasons, matched_ids, actions, acct, facts, why + ".")

    def _body(self, decision, reasons, matched, actions, acct, facts, explanation):
        body = {"decision": decision, "reason_codes": reasons, "matched_rules": matched,
                "actions": actions, "balance_after": self.avail[acct]}
        if facts is not None:
            body["facts"] = facts
        body["explanation"] = explanation
        return body
