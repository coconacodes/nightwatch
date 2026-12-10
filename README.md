# Night Watch — Byte City Bank real-time rule engine

Mission 01 (online preliminary) of the Byte City AI Hackathon, RUET CSE Fest 2K27.
One HTTP service that applies the risk desk's spoken-English fraud rules to every event of a night,
keeps each night's balances, holds and freezes, and survives messy delivery.

## Endpoints
- `GET /health` → `{"status":"ok"}`
- `POST /decide` → one event in, one decision out (Problem Statement §7–8)

## How it works
1. **Validate** the event (`engine.validate_event`): `400 MALFORMED_JSON / MISSING_FIELD / INVALID_FIELD / UNKNOWN_TYPE / UNKNOWN_SESSION / UNKNOWN_ACCOUNT`.
2. **Order** it (`app.py`): every night runs strictly in `seq` order. An early event waits until the missing one arrives or `gap_timeout_ms` passes, then the gap is given up. Duplicates get the stored answer; a changed payload gets `409 PAYLOAD_MISMATCH`; a late copy of a given-up seq gets `409 STALE_SEQ`.
3. **Compile** the rules (`compiler.py`): a hand-written parser turns each English rule into `{when, decision, reason, freeze, stop}` using the desk's conventions (Rule Language §1.7) and the keyword table (§2). A rule it cannot read is skipped and logged rather than failing the whole ruleset.
4. **Decide** (`engine.Night`): money in → credit; frozen → `ACCOUNT_FROZEN`; short of funds → `INSUFFICIENT_FUNDS`; else the rule engine (priority order, stop flags, strictest decision wins), then hold capacity per Dhaka hour, then freeze, then the money effect. Analyst verdicts release or capture holds and mark confirmed-fraud payees.
5. **Facts**: every feature and built-in fact read by an enabled rule is computed from the night's history and returned in `facts`.

## Run locally
```bash
pip install -r requirements.txt
uvicorn app:app --port 8000 --workers 1
python tests/replay.py data/night0.json                    # in-process replay of Night 0
python tests/replay.py data/night0.json http://localhost:8000
python tests/test_engine.py                                  # edge-case tests
python tests/compile_check.py                                # compiler probe cases (Rule Language 1.7)
python tests/test_compiler.py                                # 22 hand-written compiler cases
python tests/test_api.py http://localhost:8000               # black-box HTTP: concurrency, gaps, duplicates, burst
python tests/test_ui.py                                      # console route tests
python ui_check.py http://localhost:8000                     # headless browser check + screenshots
```
State is in memory, so run exactly **one worker** in **one long-running process**. Serverless hosting (for example Vercel) starts several instances that do not share memory, so a night started on one instance is unknown to the next request (`400 UNKNOWN_SESSION`). Use Render, Railway or Fly.

## Console (for people; the grader never uses it)
Open `/` or `/ui`. Everything on it comes from the real engine: a demo night is sent through the same `POST /decide` route under a session id that starts with `demo-`.

![Night replay](docs/screenshots/replay-1366x768.png)

- **Night replay**: the arrival lane above the seq lane, with connectors. A pink crossing means an event arrived early and waited for its turn. Play, pause, step, speed and restart. Drop any Night JSON file to replay it.
- **Decision inspector** (select a card): the money before and after, each rule in evaluation order with every leaf's value and result, the facts, and the request and response JSON.
- **Rule Studio**: English in, exact rule out, with the stages (parser, schema check, text cross-check) and their timings. *Try on event* judges the new rule against a stored event of the demo night, read-only.
- **Ledger and risk**: balance chart per account, analyst capacity per hour, open holds, frozen accounts.
- **Status bar**: health, sessions, and p50/p95 latency of `/decide` over the last 100 requests.

| Route | What it does |
|---|---|
| `GET /ui`, `GET /` | the console page (`static/`) |
| `POST /api/demo/replay` | `{"builtin":"night0"}` or a Night file → every delivery with status, body, latency, expected answer and match |
| `GET /api/session/{id}` | snapshot of a demo night (balances, holds, capacity, live ruleset); non-`demo-` ids get 404 |
| `POST /api/compile` | `{"text": ...}` → rule, cross-check, stages, cache flag; 10 calls per minute per IP |
| `POST /api/try-rule` | `{session_id, rule_text, seq}` → each leaf's value and result; changes nothing |
| `POST /api/evaluate` | judge a compiled rule against values you give |
| `GET /api/stats` | health, session counts, p50/p95 of `/decide` |

All data is escaped before it is put on the page; memos and rule texts are shown as text, never markup. No CDN, no build step, no external files: plain HTML, CSS and JavaScript. See `docs/UI_WALKTHROUGH.md`.

## Deploy (Render)
New Web Service from this repo → it picks up `render.yaml` (build `pip install -r requirements.txt`, start `uvicorn app:app --host 0.0.0.0 --port $PORT --workers 1`). Any host that runs one long-lived Python process works (Railway, Fly). Not suitable for multi-instance serverless: state is per process.

## Tech stack
Python 3.12, FastAPI, Uvicorn. No database, no environment variables, no API keys.

## AI models and tools
- **Rule reading:** no LLM at runtime; a deterministic hand-written parser (`compiler.py`).
- **AI coding assistant:** Claude Code (Anthropic) was used to write this code with the team.

## Authors
- [coconacodes](https://github.com/coconacodes), Byte City AI Hackathon (RUET CSE Fest 2K27), Mission 01: Night Watch.

## Credits
- [FastAPI](https://fastapi.tiangolo.com/) (MIT), [Uvicorn](https://www.uvicorn.org/) (BSD-3), [httpx](https://www.python-httpx.org/) (BSD-3, tests)
- `data/night0.json`: the organisers' Night 0 practice file (night P-03), used only as a test fixture.

## Assumptions
- A rule the parser cannot read is skipped and logged, and the event still answers ACK, instead of `422 COMPILATION_FAILED`. Rule Language §1.8: a 422 always fails that event, and after a failed SESSION_START the night runs with no rules at all, so skipping one rule loses fewer answers. A skipped rule never runs as an always-true condition (tested in `tests/test_compiler.py`).
- A count over a window the keyword table does not define, or any other undefined description, compiles to a fact the engine does not know, which reads as missing (Rule Language §2).

## Known limitations
- The English parser covers the desk's published conventions and the keyword table; unusual wording can make a rule unreadable (it is then skipped).
- When several matched rules disagree, the strictest decision wins (DECLINE > HOLD > APPROVE) and `reason_codes` lists the matched rules' reasons in evaluation order; the statement does not spell this out.
