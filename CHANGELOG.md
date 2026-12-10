# Changelog

Newest first. Branch `console-v2` only; `main` (the submitted service) is not changed.

## 2026-12-10
- **Feature inventory** (`docs/FEATURES.md`): every route and screen with the problem it solves, and what gets cut, merged or reworked.
- **Explanation video script** (`docs/DEMO_VIDEO_SCRIPT.md`): 2 minutes, six scenes, every number taken from Night 0.
- **Keyword table** (`data/keywords.json`): the organisers' meanings for all 95 keywords, parsed from the Rule Language PDF. A test checks that the engine's features and built-ins match it exactly. New route `GET /api/keywords`.
- **Backtest** (`POST /api/backtest`): replays a night twice through `/decide`, as it is and with a new rule added to every ruleset, then lists each payment's decision before and after. Rate-limited to 10 a minute per IP.
- **Practice night** (`data/practice_night.json`, made by `tools/make_practice_night.py`): 25 events made by the team, with an account takeover and freeze, a mule ring, card testing, a hold over capacity, analyst verdicts and a rules update. It carries no expected answers, so the console never shows a score for it.
- Tests: `tests/test_ui.py` gains 7 checks (keyword table, backtest, practice night). 27/27 pass; replay of Night 0 is still 7/7.
