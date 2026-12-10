# Feature inventory (Step 1)

One line each: **problem it solves → who has it → how we prove it works.** Then the decision.

## API

| Route | Problem → who → proof | Decision |
|---|---|---|
| GET /health | The grader must know the service is up → organisers' grader → `tests/test_api.py`, `tests/test_ui.py` | Keep, never change |
| POST /decide | Decide every event of a night, in seq order, with facts → the bank / the grader → `tests/replay.py data/night0.json` 7/7, `tests/test_engine.py`, `tests/test_api.py` | Keep, never change |
| GET / and GET /ui | Someone opening the URL sees nothing useful → judges → Playwright `ui_check.py` | Keep |
| GET /status | A curl user wants JSON status → operators | Merge: same data as /api/stats; keep only as a short alias |
| POST /api/compile | A risk officer can't check that the English rule became the exact rule → risk officer → 22 compiler cases through the UI | Keep; add a read-back sentence |
| POST /api/evaluate | Evaluate a rule on values typed by hand → nobody: no screen uses it | **Cut** (Try it on an event covers it with real values) |
| POST /api/demo/replay (+ /api/replay) | Nobody can see how late, duplicate or out-of-order events are handled → judges → 7/7 against expected answers | Keep; drop the /api/replay alias |
| GET /api/session/{id} | The ledger must come from the live session → anyone checking money impact → `test_ui.py` | Keep (demo- ids only) |
| POST /api/try-rule | A rule's effect is invisible until it runs → risk officer → seq 6 HOLD with failed logins 2 | **Rework**: stateless (works on serverless), the event can be edited, shows the final decision |
| POST /api/backtest (new, on this branch) | "What would this rule change tonight?" → risk officer → `test_ui.py` | **Merge** into Try it on an event, as the "every payment tonight" choice |
| GET /api/keywords (new) | Fact keys like `f.failed_logins_45m` mean nothing to a newcomer → everyone → keyword table matches the engine exactly (`test_ui.py`) | Keep: feeds every tooltip |
| GET /api/stats | Nobody knows if the service is healthy → everyone → `test_ui.py` | Keep; add compiler mode and nights in memory |
| POST /api/demo/reset (to add) | No way back to a clean page → judges | Add: clears demo- sessions only |

## Screens

| Screen | Problem → who → proof | Decision |
|---|---|---|
| Header: night picker, file drop, "Run Night 0" | Start a replay → judges | **Move** into "Replay a night". The header gets "Run the demo" and "Reset demo" |
| Skyline hero | Shows the night at a glance, but repeats the replay lanes | **Merge**: becomes the overview inside "Replay a night" (one tower per event; clicking one answers "Why this decision?") |
| Five number tiles | Numbers without a question behind them ("random numbers") | **Cut**. The score goes beside the replay, latency into the status bar, held and frozen money into "Money and risk" |
| "What happened tonight" story | One line per event, mostly routine noise | **Merge** into the replay as "Needs attention": only HOLD, DECLINE, freezes, mismatches and errors, each with its reason and a "Why?" link. Routine events fold into one line |
| Replay lanes, play/step/restart/speed | Arrival order against processing order → judges → 7/7, crossing for seq 3/4 | Keep |
| Inspector drawer | "Why was this transfer held?" → analysts, judges → seq 6 HOLD, 65,000, failed logins 2 | **Rework** into the section "Why this decision?", in the order: decision, matched rules, facts, balance before/after, explanation; JSON behind "Show details" |
| Rule Studio (examples, stage pipeline, cross-check, JSON) | Check a rule → risk officer | Keep; add the read-back; stage timings and JSON go behind "Show details" |
| Try on event | See a rule work on real data → risk officer | Rework (see the API table): prefilled with seq 6, editable, plus "every payment tonight" |
| Ledger tab: tiles, balance chart, capacity, holds, frozen | Money impact of the rules → bank → live snapshot | Keep as "Money and risk"; cut the tiles that repeat other numbers |
| Tabs (Studio / Ledger) | Hide half the page from a first-time judge | **Cut**: one page, three numbered steps |
| Status bar | Is the service healthy? → everyone | Keep; refresh every 10 s, add compiler mode, show a banner when the server can't be reached |
| Practice night (new, team-made) | Night 0 has one payment, so money, alerts and backtests show almost nothing | Keep as a second built-in night, labelled "team-made, no expected answers", so it never shows a score |
