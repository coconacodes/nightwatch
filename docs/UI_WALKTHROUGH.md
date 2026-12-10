# Night Watch console: walkthrough for the team

The console is a web page for people. The grader only calls `GET /health` and `POST /decide`, and the console does not change how either answers.

## Files

**ui_api.py** holds every console route. `app.py` only mounts it. It also holds `DecideTimer`, a thin wrapper that times each `POST /decide` and passes every byte through unchanged, and a small in-memory rate limit for `/api/compile`.

**demo.py** does the work behind the routes. `replay()` sends each delivery of a Night file to the real `/decide` route in-process, under a fresh `demo-` session id, keeping the file's out-of-order waves. It records when each request was sent and answered, and checks each answer against the file's expected one. It then works out which ruleset was live for each event and how each rule judged it, using the values the engine reported. `snapshot()` reads a demo night's balances, holds, capacity and ruleset. `try_rule()` judges a new rule against a stored event with the engine's own resolver and the history as it stood then, and puts everything back.

**static/index.html** is the page skeleton. **static/styles.css** starts with the design tokens (colours, spacing, radii, font sizes) and uses only those after that. **static/app.js** has the shared helpers (escaping, icons, JSON colouring, the condition tree), the header, the status bar and start-up. **static/replay.js**, **inspector.js**, **studio.js** and **ledger.js** each draw one screen.

## Screens

**Night replay.** Cards in the top lane are in the order the server received them; cards in the bottom lane are in seq order, as the engine processed them. The animation plays the real send and answer times in order: a card shows "waiting…" until the server answered it. When an event arrived early, its connector crosses another one and is drawn in pink.

**Decision inspector.** Opened by selecting a card (Enter works too; Esc closes it). It shows the money before and after, every rule in evaluation order with each leaf's value and true/false, which rule matched, the facts, and the raw request and response.

**Rule Studio.** Type a rule in English and compile it. The stages show the word count, the parser, a schema check, and a cross-check that every number and quoted value in the text appears in the rule and that freeze and stop match the words. *Try on event* asks the server how the new rule would judge an event of the current demo night, without changing the night.

**Ledger and risk.** Counters, a balance chart per account with holds in amber and declines in red, analyst slots used per hour, open holds and frozen accounts. All come from the night's answers and the engine's snapshot.

**Status bar.** Health, how many grader and demo nights are in memory, and the median and 95th-percentile time of the last 100 `/decide` requests.
