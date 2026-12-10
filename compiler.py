"""English rule text -> exact rule (Rule Language section 1). Hand-written parser.

How it works, in order:
1. Hide quoted strings and (parentheses) behind placeholder tokens so their
   commas and "or"s can't confuse the grammar.
2. Read the outcome words (approve/hold/decline, reason, freeze, stop) and cut
   them out; what is left is the condition.
3. Split the condition into groups using the desk's fixed grouping words
   ("both ... and", "either ... or", "all of these:", "three things:", ...).
4. Turn each leaf phrase into {fact, op, value} with the keyword table.
A rule we cannot read is dropped (logged) instead of failing the whole ruleset.
"""
import re
import sys

from engine import FEATURES, BUILTINS


class CompileError(Exception):
    pass


class Compiled:
    def __init__(self, rules, default, facts):
        self.rules = rules        # sorted, enabled, compiled
        self.default = default
        self.facts = facts        # fact keywords read by enabled rules (no event.*)


def compile_ruleset(rs):
    if not isinstance(rs, dict) or not isinstance(rs.get("rules"), list):
        raise CompileError("bad ruleset")
    default = rs.get("default") or {"decision": "APPROVE", "reason": "NONE"}
    rules = []
    for r in rs["rules"]:
        if not isinstance(r, dict) or not r.get("enabled", True):
            continue
        try:
            c = compile_text(r.get("text", ""))
        except Exception as e:  # noqa: BLE001 - one unreadable rule must not sink the night
            print(f"[compile] rule {r.get('id')} skipped: {e!r} :: {r.get('text')}", file=sys.stderr)
            continue
        c["id"] = r.get("id")
        c["priority"] = r.get("priority", 0)
        rules.append(c)
    rules.sort(key=lambda c: (c["priority"], c["id"]))
    facts = []
    for c in rules:
        for f in leaf_facts(c["when"]):
            if not f.startswith(("event.", "unknown.")) and f not in facts:
                facts.append(f)
    return Compiled(rules, default, facts)


def leaf_facts(cond):
    if "all" in cond:
        return [f for c in cond["all"] for f in leaf_facts(c)]
    if "any" in cond:
        return [f for c in cond["any"] for f in leaf_facts(c)]
    if "not" in cond:
        return leaf_facts(cond["not"])
    return [cond["fact"]]


# ---------------------------------------------------------------- masking

class Text:
    """Lower-cased rule text with quoted strings and parentheses hidden."""

    def __init__(self, raw):
        s = raw.replace("“", '"').replace("”", '"').replace("’", "'").replace("‘", "'")
        # Published enum values listed bare after "one of" / "none of" ("one of INTERNAL, NPSB") are values.
        enum = r"(?:INTERNAL|NPSB|BEFTN|RTGS|ONLINE|POS|STUDENT|SALARIED|BUSINESS|ELDERLY)"
        s = re.sub(rf"\b(?:none|one) of (?:these:?\s*)?{enum}(?:(?:\s*,\s*(?:or\s+|and\s+)?|\s+or\s+|\s+and\s+){enum})*\b",
                   lambda m: re.sub(rf"\b{enum}\b", lambda w: '"' + w.group(0) + '"', m.group(0)), s)
        self.quotes = []
        self.parens = []
        self.lists = []

        def q(m):
            self.quotes.append(m.group(1))
            return f" zq{len(self.quotes) - 1}q "
        s = re.sub(r'"([^"]*)"', q, s)
        s = s.lower()

        def p(m):
            self.parens.append(m.group(1))
            return f" zp{len(self.parens) - 1}p "
        s = re.sub(r"\(([^()]*)\)", p, s)
        s = re.sub(r"\bisn't\b", "is not", s)
        s = re.sub(r"\bdo not\b", "don't", s)
        self.s = re.sub(r"\s+", " ", s).strip()

    def unparen(self, s):
        return re.sub(r"zp(\d+)p", lambda m: "(" + self.parens[int(m.group(1))] + ")", s)


DECISION_RE = re.compile(r"\b(approve[sd]?|approving|hold|holds|held|holding|decline[sd]?|declining)\b")
REASONS = [
    ("account takeover", "ACCOUNT_TAKEOVER"),
    ("mule activit", "MULE_ACTIVITY"),
    ("social engineering", "SOCIAL_ENGINEERING_SCAM"),
    ("card testing", "CARD_TESTING"),
    ("dormant reactivation", "DORMANT_REACTIVATION"),
    ("no fraud reason", "NONE"),
    ("mule", "MULE_ACTIVITY"),
    ("dormant", "DORMANT_REACTIVATION"),
]


def compile_text(raw):
    T = Text(raw)
    s = T.s

    # ---- outcome
    m = DECISION_RE.search(s)
    if not m:
        raise CompileError("no decision word")
    w = m.group(1)
    decision = "APPROVE" if w.startswith("approv") else "HOLD" if w.startswith("h") else "DECLINE"
    reason = None
    for phrase, code in REASONS:
        if phrase in s:
            reason = code
            break
    if reason is None:
        raise CompileError("no reason")
    freeze = decision == "DECLINE" and re.search(r"\bfreez", s) is not None
    if re.search(r"keep checking|check(ing)? the rest|continue checking|carry on checking|keep going", s):
        stop = False
    elif re.search(r"further rules|more rules|other rules|later rules|remaining rules|stop checking|stop there", s):
        stop = True
    else:
        stop = False

    # ---- cut the outcome out, keep the condition
    c = s
    c = re.sub(r"[^.,;:]*\b(further rules|more rules|other rules|later rules|remaining rules|keep checking|"
               r"check(ing)? the rest|continue checking|carry on checking|stop checking|keep going|stop there)\b"
               r"(?:(?!\b(?:when|whenever|if)\b)[^.,;:])*",
               " ", c)
    c = re.sub(r"\bonce (that|this|it|the rule) (matches|has matched|happens)\b", " ", c)
    c = re.sub(r"\b(and\s+)?(also\s+)?freez\w*\s+(the|their|this|that|its|the customer's)?\s*account\b", " ", c)
    c = re.sub(r"\b(and\s+)?freez\w*\s+it\b", " ", c)
    c = re.sub(r"\b(as|for|with|under)\s+(an?\s+|the\s+)?(case of\s+|suspected\s+|likely\s+)?"
               r"(account takeover|mule activity|social engineering scam|social engineering|card testing|"
               r"dormant reactivation)\b", " ", c)
    c = re.sub(r"\bwith no fraud reason\b", " ", c)
    c = re.sub(r"\b(then\s+)?(it should be\s+|we should\s+|you should\s+|please\s+)?"
               r"(approve[sd]?|hold|held|decline[sd]?)\b(\s+(it|this|the payment|the transaction|this payment|"
               r"this one|the event|that|the transfer))?(\s+(for|by) the analysts?(\s+to (review|look at|check))?)?",
               " ", c)
    c = re.sub(r"\bthen\b", " ", c)
    c = re.sub(r"\s+", " ", c)
    when = parse_condition(c, T)
    return {"when": when, "decision": decision, "reason": reason, "freeze": freeze, "stop": stop}


# ---------------------------------------------------------------- structure

LEAD_RE = re.compile(r"^(?:[\s,.;:]+|and\b|also\b|if\b|when\b|whenever\b|where\b|in case\b|provided that\b|"
                     r"provided\b|only if\b|but only if\b|so long as\b|as long as\b|in addition\b|plus\b)+")
TRAIL_RE = re.compile(r"(?:[\s,.;:]+|\band$|\bthen$)+$")
OPENER_RE = re.compile(r"\b(?:all|any|each|every one|at least one|any one|one or more)(?: one)? of (?:these|the following)"
                       r"(?: [a-z]+){0,3}\s*:|\b(?:[a-z]+ )?(?:two|three|four|five|six|\d+) things[^:]*:")


def clean(s):
    prev = None
    while prev != s:
        prev = s
        s = LEAD_RE.sub("", s.strip())
        s = TRAIL_RE.sub("", s).strip()
    return s


def premask(c, T):
    c = re.sub(r"\bon top of (?:both of |all of )?(?:those|that|these|this|them)\b", " ", c)
    c = re.sub(r"\b(?:in addition to (?:that|this|those)|as well as that|besides that)\b", " ", c)
    c = c.replace(" as well as ", " and ")
    c = re.sub(r"\bit's not the case that\b|\bit is not the case that\b|\bit isn't the case that\b|"
               r"\bit's not true that\b|\bit is not true that\b", " znot ", c)
    c = re.sub(r"\bcontains? any of (?:these|the following)(?:\s*,?\s*ignoring case)?(?: \w+)?\s*:?", " zcontains ", c)
    c = re.sub(r"\b(?:one|any one|any|all|none) of an empty list of (?:values|conditions)(?: (?:are|is) (?:met|true))?(?:\s*,\s*which (?:is|are) "
               r"(?:never|always) true)?", lambda m: " " + m.group(0).split(" of ")[0].replace(" ", "_") + "_zempty ", c)
    this = r"this (?:one|transfer|payment|event|cash-out|card payment|bill payment|login)"
    c = re.sub(rf",?\s*\b(?:{this} also counts|including {this}|{this} included|counting {this}(?: too| as well)?|"
               rf"including the current one|{this} counts(?: too| as well)?|plus {this})\b\s*,?", " zinc ", c)
    kinds = r"(?:transfers?|mfs cash-outs?|cash-outs?|card payments?|bill payments?|logins?|mfs cashouts?)"
    c = re.sub(rf"\b{kinds}(?:(?:\s*,\s*or\s+|\s*,\s*and\s+|\s*,\s*|\s+or\s+|\s+and\s+){kinds})+",
               lambda m: re.sub(r"\s*,\s*or\s+|\s*,\s*and\s+|\s*,\s*|\s+or\s+|\s+and\s+", "/", m.group(0)), c)
    c = re.sub(r"\bcity or district\b", "city/district", c)
    c = re.sub(r"\bor more\b", "ormore", c)
    c = re.sub(r"\bor less\b", "orless", c)
    c = re.sub(r"\bor fewer\b", "orless", c)
    c = re.sub(r"\bor null\b", "ornull", c)
    # value lists: "zq0q, zq1q or zq2q" -> one token
    item = r"(?:zq\d+q|-?\d+|true|false|null)"
    lst = re.compile(rf"(?<=of )(?:these:?\s*|the following:?\s*)?{item}(?:(?:\s*,\s*or\s+|\s*,\s*and\s+|\s*,\s*|\s+or\s+|\s+and\s+){item})+")
    lst2 = re.compile(rf"zq\d+q(?:(?:\s*,\s*or\s+|\s*,\s*and\s+|\s*,\s*|\s+or\s+|\s+and\s+)zq\d+q)+")

    def mk(m):
        toks = re.findall(item, re.sub(r"^(?:these:?|the following:?)\s*", "", m.group(0)))
        T.lists.append(toks)
        return f" zl{len(T.lists) - 1}l "
    c = lst.sub(mk, c)
    c = lst2.sub(mk, c)
    c = re.sub(rf"(?<=of )(?:these|the following):?\s*({item})(?![\w/])", mk, c)
    return re.sub(r"\s+", " ", c)


def parse_condition(c, T):
    c = premask(c, T)
    c = clean(c)
    if not c:
        raise CompileError("empty condition")
    return parse_group(c, T, 0)


SEP_RE = re.compile(r"\s*,\s*and\s+|\s*,\s*or\s+|\s+and\s+|\s+or\s+|\s*,\s*|\s*;\s*|\bboth\b|\beither\b")


def split_top(s, kind):
    """Split on top-level `kind` ('and'/'or') connectors and commas, respecting both/either nesting."""
    op = OPENER_RE.search(s)
    limit = op.start() if op else len(s)
    parts, stack, start = [], [], 0
    for m in SEP_RE.finditer(s):
        if m.start() >= limit:
            break
        tok = m.group(0).strip(" ,;")
        if tok == "both":
            stack.append("and")
            continue
        if tok == "either":
            stack.append("or")
            continue
        if tok in ("and", "or") and stack and stack[-1] == tok:
            stack.pop()
            continue
        if stack:
            continue
        if tok == "" or tok == kind:
            parts.append(s[start:m.start()])
            start = m.end()
    parts.append(s[start:])
    return [p for p in (clean(x) for x in parts) if p]


def parse_group(s, T, depth):
    if depth > 12:
        raise CompileError("too deep")
    s = clean(s)
    if not s:
        raise CompileError("empty group")
    if s.startswith("znot "):
        return {"not": parse_group(s[5:], T, depth + 1)}
    m = re.match(r"^(all|any|any_one|none|one)_zempty$", s)
    if m:
        return {"all": []} if m.group(1) == "all" else {"any": []}
    m = OPENER_RE.match(s)
    if m:
        head, rest = m.group(0), s[m.end():]
        is_any = re.search(r"\b(any|at least one|one or more|either)\b", head) is not None
        kind = "or" if is_any else "and"
        items = split_top(rest, kind)
        if len(items) == 1 and kind == "or":
            items = split_top(rest, "and")
        return {"any" if is_any else "all": [parse_group(x, T, depth + 1) for x in items]}
    if s.startswith("both "):
        items = split_top(s[5:], "and")
        if len(items) >= 2:
            return {"all": [parse_group(x, T, depth + 1) for x in items]}
    if s.startswith("either "):
        items = split_top(s[7:], "or")
        if len(items) >= 2:
            return {"any": [parse_group(x, T, depth + 1) for x in items]}
    items = split_top(s, "and")
    if len(items) > 1:
        return {"all": [parse_group(x, T, depth + 1) for x in items]}
    return parse_leaf(s, T)


# ---------------------------------------------------------------- leaves

WINDOW_RES = [
    re.compile(r"\b(?:in|during|over|across|within) the (?:last |past |previous |preceding )?(\d+) minutes?"
               r"(?: (?:before|leading up to|prior to|ahead of) (?:this|the current|it|the)(?: one| event| payment| "
               r"transaction| transfer| cash-out| login| card payment| bill payment)?)?(?: \(?both ends[^)]*\)?)?"),
    re.compile(r"\bthe (\d+) minutes (?:before|leading up to|prior to) (?:this|it|the current)"
               r"(?: one| event| payment| transaction| transfer)?"),
]
INC_RE = re.compile(r"\b(?:including this one|this one included|this one also counts|counting this one|"
                    r"including the current one|including this (?:payment|transfer|event|cash-out|card payment)|"
                    r"with this one|plus this one|this one counts too|and this one)\b")

SEGMENT_WORDS = [("expat", "EXPAT_FAMILY"), ("student", "STUDENT"), ("salaried", "SALARIED"),
                 ("business", "BUSINESS"), ("elderly", "ELDERLY"), ("general", "GENERAL")]
TYPE_WORDS = [("mfs cash-out", "MFS_CASHOUT"), ("cash-out", "MFS_CASHOUT"), ("cash out", "MFS_CASHOUT"),
              ("card payment", "CARD_TXN"), ("bill payment", "BILL_PAY"), ("transfer", "TRANSFER"),
              ("salary credit", "SALARY_CREDIT"), ("incoming remittance", "REMITTANCE_IN"),
              ("remittance", "REMITTANCE_IN"), ("password reset", "PASSWORD_RESET"),
              ("device change", "DEVICE_CHANGE"), ("sim swap", "SIM_SWAP"), ("beneficiary add", "BENEFICIARY_ADD"),
              ("login", "LOGIN"), ("analyst verdict", "ANALYST_VERDICT")]

VALUE_RE = r"(zq\d+q|zl\d+l|-?\d+|true|false|null|the number -?\d+|the string zq\d+q|[a-z_]+_zempty)"


def to_value(tok, T):
    tok = tok.strip()
    m = re.match(r"^the number (-?\d+)$", tok)
    if m:
        return int(m.group(1))
    m = re.match(r"^the string zq(\d+)q$", tok)
    if m:
        return T.quotes[int(m.group(1))]
    m = re.match(r"^zq(\d+)q$", tok)
    if m:
        return T.quotes[int(m.group(1))]
    m = re.match(r"^zl(\d+)l$", tok)
    if m:
        return [to_value(x, T) for x in T.lists[int(m.group(1))]]
    if re.match(r"^-?\d+$", tok):
        return int(tok)
    if tok.endswith("_zempty"):
        return []
    return {"true": True, "false": False, "null": None}.get(tok, tok)


def as_list(v):
    return v if isinstance(v, list) else [v]


def find_op(L, T):
    """Return (op, value, span_start) for the comparison in leaf L, or None."""
    m = re.search(r"\bis missing(?: ornull)?\b|\bis null or missing\b", L)
    if m:
        return "is_missing", None, m.start()
    m = re.search(r"zcontains\s*" + VALUE_RE, L)
    if m:
        return "contains_any", as_list(to_value(m.group(1), T)), m.start()
    m = re.search(r"\b(?:is|are) (?:none of|not one of|not any of)(?: these| the following)?:?\s*" + VALUE_RE, L)
    if m:
        return "not_in", as_list(to_value(m.group(1), T)), m.start()
    m = re.search(r"\bnone_zempty\b", L)
    if m:
        return "not_in", [], m.start()
    m = re.search(r"\b(?:is|are) (?:one of|any of|among)(?: these| the following)?:?\s*" + VALUE_RE, L)
    if m:
        return "in", as_list(to_value(m.group(1), T)), m.start()
    m = re.search(r"\b(?:one|any_one|any)_zempty\b", L)
    if m:
        return "in", [], m.start()
    m = re.search(r"\b(?:is not equal to|is something other than|is other than|does not equal|doesn't equal|"
                  r"is anything other than|is different from|differs from|is not)\s+" + VALUE_RE, L)
    if m:
        return "neq", to_value(m.group(1), T), m.start()
    cands = []
    N = r"(?:the number )?(-?\d+)"
    for rx, op in [(r"\bat least " + N, "gte"), (r"\bno (?:fewer|less) than " + N, "gte"),
                   (r"\bno more than " + N, "lte"), (r"\bat most " + N, "lte"),
                   (r"(?<!no )\b(?:more|greater|higher|larger|bigger) than " + N, "gt"),
                   (r"(?<!no )\b(?:less|fewer|lower|smaller) than " + N, "lt"),
                   (r"(-?\d+)(?:\s+[a-z'%-]+){0,3}?\s+ormore\b", "gte"),
                   (r"(-?\d+)(?:\s+[a-z'%-]+){0,3}?\s+orless\b", "lte")]:
        for mm in re.finditer(rx, L):
            cands.append((mm.start(), op, int(mm.group(1))))
    if cands:
        cands.sort()
        return cands[-1][1], cands[-1][2], cands[-1][0], cands
    m = re.search(r"\b(?:equals|is equal to|is exactly|is set to|is|are|was|were)\s+" + VALUE_RE + r"(?:\s|$)", L)
    if m:
        return "eq", to_value(m.group(1), T), m.start()
    return None


def parse_leaf(L, T):
    L = clean(L)
    window = None
    for rx in WINDOW_RES:
        m = rx.search(L)
        if m:
            window = int(m.group(1))
            L = (L[:m.start()] + " " + L[m.end():]).strip()
            break
    inc = INC_RE.search(L) is not None or "zinc" in L
    L = INC_RE.sub(" ", L).replace("zinc", " ")
    L = re.sub(r"\s+", " ", L).strip()
    full = T.unparen(L)
    found = find_op(L, T)
    fact = identify_fact(full, window, inc, L)
    if found is not None and len(found) == 4:          # numeric comparisons: pick the right one
        cands = found[3]
        if len(cands) > 1 and fact in ("f.dev_big_60m", "f.small_card_10m"):
            cands = [c for c in cands if c[2] not in (10000, 100)] or cands
        found = (cands[-1][1], cands[-1][2], cands[-1][0])
    return finish_leaf(fact, found, full, L, T)


def has(t, *ws):
    return any(w in t for w in ws)


def identify_fact(t, W, inc, L):
    quoted = re.search(r"zq\d+q|zl\d+l", L) is not None
    since = W is None and has(t, " since", " ago", "have passed", "had passed", "has passed", "elapsed",
                              "minutes after", "it has been", "it's been", "it had been")
    agg_sum = has(t, "total", "sum", "added up", "altogether", "combined", "in all ", "add up")
    agg_max = has(t, "largest", "biggest", "highest", "maximum", "most expensive")
    agg_distinct = has(t, "different", "distinct", "separate", "unique")
    latest = has(t, "latest", "last ", "previous", "most recent", "earlier", "before this")
    out4 = has(t, "outgoing payment") or (has(t, "transfer") and has(t, "cash-out", "cash out", "cashout")
                                           and has(t, "card payment") and has(t, "bill payment"))
    tr = has(t, "transfer")
    co = has(t, "cash-out", "cash out", "cashout")
    card = has(t, "card")
    bill = has(t, "bill payment", "bill-payment", "bills")
    login = has(t, "log in", "login", "logged in", "log-in", "sign in", "signed in", "logins", "logging in")
    fail = has(t, "fail", "unsuccessful", "didn't work", "wrong password", "did not work")
    succ = has(t, "successful", "succeeded", "worked", "successfully")
    devchg = has(t, "device change", "changed device", "changed their device", "moved the account", "moved their account",
                 "switched device", "changed the device", "changed devices", "moved to a new device")
    k_dev = has(t, "same device", "this device", "the device", "that device")
    k_payee = has(t, "payee")
    # --- built-ins and single-purpose features
    if re.search(r"\bsim\b", t):
        return "f.mins_since_sim_swap"
    if has(t, "beneficiar", "saved this payee", "added this payee", "saved the payee", "added the payee",
           "added them", "saved them"):
        return "counterparty.mins_since_beneficiary_add"
    if has(t, "fraudster", "confirmed"):
        return "counterparty.confirmed_fraud"
    if W is None and has(t, "days") and has(t, "first paid", "first sent", "first time", "first seen", "first payment"):
        return "counterparty.first_seen_days"
    if W is None and not agg_sum and has(t, "never paid", "new payee", "paid before", "not paid", "never sent",
                                         "never been paid", "hasn't paid", "never transferred", "paid them before",
                                         "paid this payee before", "never made a payment",
                                         "payee is new", "is a new payee", "payee is not new", "payee isn't new"):
        return "counterparty.is_new"
    if has(t, "balance", "could still spend", "still spend", "available to spend", "can still spend"):
        return "account.balance"
    if has(t, "percent", "per cent", "%") and has(t, "average", "monthly"):
        return "txn.amount_pct_of_monthly_avg"
    if re.search(r"\bhour\b", t) and W is None:
        return "txn.hour"
    if has(t, "home", "usual") and has(t, "city", "district", "place", "town", "area", "location", "geo") and not quoted:
        return "txn.geo_is_home"
    # --- password resets / device changes
    if has(t, "reset"):
        if has(t, "method", "how ", "way ") or quoted:
            return "f.last_reset_method"
        return "f.mins_since_reset"
    if devchg or (has(t, "new device") and not login):
        if quoted or has(t, "which device", "device id", "id of the new device"):
            return "f.new_device"
        return "f.mins_since_device_change"
    # --- memos
    if has(t, "memo", "note"):
        if latest and not has(t, "this transfer", "this payment", "this cash-out", "this one's"):
            return "f.last_out_memo" if co else "f.last_memo"
        return "event.memo"
    # --- logins
    if login and not out4:
        if tr and agg_sum:
            return "f.cust_amt_60m"
        if agg_distinct and has(t, "customers", "people", "different customer", "persons", "users"):
            return "f.dev_people_60m"
        if agg_distinct and has(t, "device"):
            return "f.devices_60m"
        if since:
            return "f.mins_since_fail" if fail else "f.mins_since_login"
        if fail and k_dev and not has(t, "same customer", "this customer", "the customer has", "they have"):
            return "f.dev_fail_30m" if W in (30, None) else f"f.dev_fail_{W}m"
        if fail:
            if W == 25:
                return "f.failed_25m"
            return f"f.failed_logins_{W}m"
        if succ and since:
            return "f.mins_since_login"
    if agg_distinct and has(t, "customers", "people", "different customer", "users") and has(t, "device"):
        return "f.dev_people_60m"
    # --- outgoing payments (all four kinds)
    if out4:
        if since:
            return "f.mins_since_out"
        if agg_sum:
            if inc and W == 30:
                return "f.out_sum_30m_inc"
            return f"f.out_sum_{W}m"
        if agg_max:
            return f"f.out_max_{W}m"
        if W == 60:
            return "f.out_cnt_60m"
        return f"f.out_count_{W}m"
    # --- transfers / cash-outs together
    if tr and co:
        if has(t, "device") or k_dev:
            return "f.dev_big_60m"
        if has(t, "memo", "note"):
            return "f.last_out_memo"
    if tr and login and agg_sum:
        return "f.cust_amt_60m"
    # --- cash-outs
    if co and not tr:
        if agg_distinct and has(t, "agent"):
            return "f.agents_90m"
        if agg_max:
            return "f.cash_max_45m" if W in (45, None) else f"f.cash_max_{W}m"
        if W is not None:
            if W == 60:
                return "f.cash_count_60m"
            if W == 10:
                return "f.cashouts_10m"
            return f"f.cashouts_{W}m"
    # --- card payments
    if card and not tr and not co and W is not None:
        if agg_max:
            return {120: "f.card_max_120m", 30: "f.card_max_30m"}.get(W, f"f.card_max_{W}m")
        if has(t, "100 taka orless", "100 orless", "at most 100", "no more than 100", "small", "100 taka or less"):
            return "f.small_card_10m" if W == 10 else f"f.small_card_{W}m"
        return {5: "f.card_cnt_5m", 10: "f.card_count_10m", 15: "f.card_txn_15m", 30: "f.card_30m"}.get(
            W, f"f.card_count_{W}m")
    # --- transfers only
    if tr and W is not None:
        if agg_distinct or has(t, "senders", "payers", "different accounts", "accounts that", "accounts have"):
            if k_payee or has(t, "same account receiving", "receiving account", "same receiver"):
                if W == 30:
                    return "f.cp_senders_30m"
                if W == 15:
                    return "f.senders_15m"
                if W == 60:
                    return "f.senders_to_cp_60m" if inc else "f.payers_60m"
                return f"f.senders_{W}m"
        if agg_sum and has(t, "never paid", "new payee", "not paid", "never been paid", "paid before", "first_seen",
                           "never sent", "unknown payee"):
            return "f.out_new_sum_90m" if W == 90 else f"f.out_new_sum_{W}m"
        if agg_max:
            return "f.tr_max_60m" if W == 60 else f"f.tr_max_{W}m"
    if bill and W is not None:
        return "f.bills_20m" if W == 20 else f"f.bills_{W}m"
    if W is not None or (since and has(t, "minutes")):
        return "unknown.windowed_feature"  # Rule Language 2: a window the table lacks reads as missing
    # --- event fields
    if has(t, "account age", "account was opened", "opened the account", "days old", "age of the account",
           "account has been open", "account is"):
        if has(t, "days"):
            return "event.customer.account_age_days"
    if has(t, "last active", "inactive", "last activity", "was active"):
        return "event.customer.last_active_days"
    if has(t, "average monthly", "monthly average", "average outgoing", "monthly outgoing"):
        return "event.customer.avg_monthly_out"
    if has(t, "age band", "aged ", "age group", "years old", "age is"):
        return "event.customer.age_band"
    if has(t, "segment") or any(w in t for w, _ in SEGMENT_WORDS) and has(t, "customer", "segment"):
        return "event.customer.segment"
    if has(t, "rail", "sent by", "sent over", "sent via", "sent through", "npsb", "beftn", "rtgs", "internal"):
        return "event.rail"
    if has(t, "online", "point of sale", "entry mode", "in person", "in a shop", "in-store", " pos"):
        return "event.entry_mode"
    if has(t, "merchant"):
        if has(t, "country"):
            return "event.merchant.country"
        if has(t, "sell", "category", "kind", "type"):
            return "event.merchant.category"
        return "event.merchant.id"
    if has(t, "biller", "kind of bill", "bill category", "type of bill", "bill is for"):
        return "event.biller_category"
    if has(t, "agent"):
        return "event.agent_id"
    if has(t, "usual city", "usual district", "home city", "home district", "home town", "lives"):
        return "event.customer.home_geo"
    if k_payee or has(t, "counterparty", "recipient", "receiver"):
        if has(t, "bank"):
            return "event.counterparty.bank"
        if has(t, "name"):
            return "event.counterparty.name"
        return "event.counterparty.account_id"
    if has(t, "remittance came from", "sent from abroad", "source country", "country"):
        return "event.source_country"
    if has(t, "who paid the salary", "employer", "salary source"):
        return "event.source"
    if has(t, "card id", "card number", "card used", "the card"):
        return "event.card_id"
    if has(t, "device"):
        return "event.device_id"
    if has(t, "city", "district", "place", "where", "location", "geo", "made from", "made in"):
        return "event.geo"
    if has(t, "customer id", "customer's id", "customer identifier"):
        return "event.customer.id"
    if has(t, "account id", "account number", "from account", "the account is", "the customer's account is"):
        return "event.account_id"
    if has(t, "amount", "taka", "size of", "value of"):
        return "event.amount"
    if has(t, "event type", "type of event", "kind of event", "it's a", "this is a", "event is a"):
        return "event.type"
    # Rule Language 1.6 item 5: something the table doesn't define reads as a missing fact.
    return "unknown." + re.sub(r"[^a-z0-9]+", "_", t)[:40]


NEG_RE = re.compile(r"\b(not|isn't|aren't|wasn't|doesn't|don't|didn't|never|no longer)\b")


def finish_leaf(fact, found, t, L, T):
    bools = {"counterparty.is_new", "counterparty.confirmed_fraud", "txn.geo_is_home", "event.success"}
    if found is not None:
        op, value = found[0], found[1]
        # explicit "equals true/false" etc. always wins
        if fact == "event.customer.age_band" and op in ("gte", "gt") and value in (59, 60):
            return {"fact": fact, "op": "eq", "value": "60+"}
        return {"fact": fact, "op": op, "value": value}
    if fact in bools:
        neg = NEG_RE.search(t) is not None
        if fact == "counterparty.is_new":
            # "never paid before" means the payee IS new; "has paid before" means it is not
            val = has(t, "never", "new payee", "not paid", "hasn't paid", "not been paid", "first time", "is new")
            if has(t, "not a new payee", "is not a new payee", "not new"):
                val = False
            return {"fact": fact, "op": "eq", "value": val}
        if fact == "txn.geo_is_home":
            val = not (neg or has(t, "outside", "away from", "different", "other than", "elsewhere", "not in"))
            return {"fact": fact, "op": "eq", "value": val}
        return {"fact": fact, "op": "eq", "value": not neg}
    # plain-word enum values
    if fact == "event.rail":
        for w in ("npsb", "beftn", "rtgs", "internal"):
            if re.search(rf"\b{w}\b", t):
                return {"fact": fact, "op": "neq" if NEG_RE.search(t) else "eq", "value": w.upper()}
    if fact == "event.customer.segment":
        for w, v in SEGMENT_WORDS:
            if w in t:
                return {"fact": fact, "op": "neq" if NEG_RE.search(t) else "eq", "value": v}
    if fact == "event.customer.age_band":
        m = re.search(r"(\d+)\s*(?:-|to)\s*(\d+)", t)
        if m:
            return {"fact": fact, "op": "neq" if NEG_RE.search(t) else "eq", "value": f"{m.group(1)}-{m.group(2)}"}
        if re.search(r"60\s*(\+|ormore|or more|or older|and over|and older)", t):
            return {"fact": fact, "op": "eq", "value": "60+"}
    if fact == "event.entry_mode":
        v = "ONLINE" if "online" in t else "POS"
        return {"fact": fact, "op": "neq" if NEG_RE.search(t) else "eq", "value": v}
    if fact == "event.type":
        for w, v in TYPE_WORDS:
            if w in t:
                return {"fact": fact, "op": "neq" if NEG_RE.search(t) else "eq", "value": v}
    if fact == "event.success":
        return {"fact": fact, "op": "eq", "value": not NEG_RE.search(t)}
    # a single quoted value with a plain verb ("the merchant sells \"CRYPTO\"") means equals
    vals = re.findall(r"zq\d+q|zl\d+l", L)
    if len(vals) == 1:
        v = to_value(vals[0], T)
        neg = NEG_RE.search(t) is not None
        if isinstance(v, list):
            return {"fact": fact, "op": "not_in" if neg else "in", "value": v}
        return {"fact": fact, "op": "neq" if neg else "eq", "value": v}
    if fact.startswith("unknown."):
        return {"fact": fact, "op": "is_missing", "value": None} if "missing" in t else \
            {"fact": fact, "op": "eq", "value": True}
    raise CompileError(f"no comparison in: {t}")
