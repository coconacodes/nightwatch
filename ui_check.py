"""Headless browser check of the console. Usage: python ui_check.py [BASE_URL]

Opens /ui, runs Night 0, checks seq 6, opens the inspector, compiles a rule,
and saves screenshots to docs/screenshots/. Fails on any browser console error.
"""
import json
import subprocess
import sys
from pathlib import Path

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
OUT = Path(__file__).resolve().parent / "docs" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)
JS = r"""
const { chromium } = require('playwright');
(async () => {
  const [base, out] = process.argv.slice(2);
  const b = await chromium.launch();
  const res = { errors: [] };
  for (const [w, h] of [[1366, 768], [1920, 1080]]) {
    const p = await b.newPage({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
    p.on('pageerror', e => res.errors.push(e.message));
    p.on('console', m => { if (m.type() === 'error') res.errors.push(m.text()); });
    await p.goto(base + '/ui');
    await p.selectOption('#speed', '4');
    await p.waitForFunction(() => document.querySelectorAll('#laneS .ev:not(.ghost)').length >= 7, null, { timeout: 30000 });
    await p.waitForTimeout(800);
    res['cards_' + w] = await p.locator('#laneS .ev').count();
    const s6 = await p.locator('#s-6').innerText();
    res.seq6_hold = /HOLD/.test(s6);
    await p.screenshot({ path: `${out}/replay-${w}x${h}.png` });
    await p.locator('#s-6').focus(); await p.keyboard.press('Enter');
    await p.waitForSelector('#drawer.open');
    const body = await p.locator('#inspBody').innerText();
    res.balance_65000 = /65,000/.test(body);
    res.fact_failed_logins_2 = /f\.failed_logins_45m\s+2/.test(body);
    await p.waitForTimeout(300);
    await p.screenshot({ path: `${out}/inspector-${w}x${h}.png` });
    await p.keyboard.press('Escape');
    await p.waitForFunction(() => !document.querySelector('#drawer').classList.contains('open'));
    await p.locator('#ruleText').scrollIntoViewIfNeeded();
    await p.waitForSelector('#studioOut .outcome', { timeout: 15000 });
    await p.selectOption('#tryEvent', '6'); await p.click('#tryBtn');
    await p.waitForSelector('#tryOut .outcome', { timeout: 15000 });
    res.studio = await p.locator('#studioOut .outcome').innerText();
    res.try = await p.locator('#tryOut .outcome').innerText();
    await p.locator('.tabs').scrollIntoViewIfNeeded();
    await p.screenshot({ path: `${out}/studio-${w}x${h}.png` });
    await p.click('#tabLedger'); await p.waitForTimeout(300);
    await p.locator('.tabs').scrollIntoViewIfNeeded();
    await p.screenshot({ path: `${out}/ledger-${w}x${h}.png` });
    await p.close();
  }
  console.log(JSON.stringify(res));
  await b.close();
})();
"""
script = OUT.parent / ".ui_check.js"
script.write_text(JS)
try:
    raw = subprocess.run(["node", str(script), BASE, str(OUT)], capture_output=True, text=True, timeout=180)
finally:
    script.unlink(missing_ok=True)
if raw.returncode:
    print(raw.stderr[-2000:]); sys.exit(1)
res = json.loads(raw.stdout.strip().splitlines()[-1])
checks = [("7 cards in the seq lane (1366)", res.get("cards_1366") == 7), ("7 cards in the seq lane (1920)", res.get("cards_1920") == 7),
          ("seq 6 shows HOLD", res.get("seq6_hold")), ("inspector shows balance 65,000", res.get("balance_65000")),
          ("inspector facts: f.failed_logins_45m = 2", res.get("fact_failed_logins_2")),
          ("Rule Studio compiled a rule", bool(res.get("studio"))), ("Try on event answered", bool(res.get("try"))),
          ("zero console errors", not res["errors"])]
for name, ok in checks:
    print(("PASS " if ok else "FAIL ") + name)
print("studio:", res.get("studio", "").replace("\n", " "), "| try:", res.get("try", "").replace("\n", " "))
if res["errors"]:
    print("errors:", res["errors"])
print("screenshots in", OUT)
sys.exit(0 if all(ok for _, ok in checks) else 1)
