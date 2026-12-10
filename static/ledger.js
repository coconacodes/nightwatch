"use strict";
/* Ledger and Risk: balances, analyst capacity, open holds and freezes, from the night's real answers. */

function balanceChart(acct, opening, rows) {
  const pts = [{ label: "start", v: opening, d: null }].concat(rows.map((r) => ({ label: `seq ${r.seq}`, v: r.response.balance_after, d: r.response.decision, r })));
  const W = 640, H = 230, P = { l: 70, r: 20, t: 20, b: 40 };
  const vals = pts.map((p) => p.v), lo = Math.min(...vals), hi = Math.max(...vals);
  const pad = (hi - lo) * 0.15 || Math.max(1, hi * 0.1);
  const y = (v) => P.t + (H - P.t - P.b) * (1 - (v - (lo - pad)) / ((hi + pad) - (lo - pad)));
  const x = (i) => P.l + (W - P.l - P.r) * (pts.length === 1 ? 0.5 : i / (pts.length - 1));
  const col = { HOLD: "var(--c-hold)", DECLINE: "var(--c-decline)", APPROVE: "var(--c-approve)" };
  const line = pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.v).toFixed(1)}`).join(" ");
  const desc = pts.map((p) => `${p.label}: ${fmt(p.v)}${p.d ? " (" + p.d + ")" : ""}`).join("; ");
  return `<figure style="margin:0 0 24px"><figcaption><b class="data">${esc(acct)}</b> <span class="muted">available balance, Taka</span></figcaption>
    <svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(`Account ${acct} available balance: ${desc}`)}">
      <line x1="${P.l}" y1="${H - P.b}" x2="${W - P.r}" y2="${H - P.b}" stroke="var(--c-border)"/>
      <text x="${P.l - 8}" y="${y(hi) + 4}" text-anchor="end">${esc(fmt(hi))}</text>
      <text x="${P.l - 8}" y="${y(lo) + 4}" text-anchor="end">${esc(fmt(lo))}</text>
      <path d="${line}" fill="none" stroke="var(--c-pink)" stroke-width="3"/>
      ${pts.map((p, i) => `<circle cx="${x(i)}" cy="${y(p.v)}" r="${p.d ? 7 : 5}" fill="${p.d ? col[p.d] || "var(--c-ack)" : "var(--c-soft)"}"><title>${esc(`${p.label}: ${fmt(p.v)} Taka${p.d ? ", " + p.d : ""}`)}</title></circle>
        <text x="${x(i)}" y="${H - P.b + 20}" text-anchor="middle">${esc(p.label)}</text>
        ${p.d ? `<text x="${x(i)}" y="${y(p.v) - 14}" text-anchor="middle">${esc(p.d)}</text>` : ""}`).join("")}
    </svg></figure>`;
}

function renderLedger(run) {
  const rows = run.rows, snap = run.snapshot || {}, cfg = run.config || {};
  const ok = rows.filter((r) => r.status === 200 && !r._dup);
  const count = (d) => ok.filter((r) => r.response.decision === d).length;
  const held = (snap.open_holds || []).reduce((s, h) => s + h.amount, 0);
  const declined = ok.filter((r) => r.response.decision === "DECLINE" && MONEY_OUT.has(r.type)).reduce((s, r) => s + (r.amount || 0), 0);
  const errors = rows.filter((r) => r.status >= 400).length;
  $("#stats").innerHTML = [
    [rows.length, "events processed"], [count("APPROVE"), "approved"], [count("HOLD"), "held for analysts"],
    [count("DECLINE"), "declined"], [taka(held), "held right now"], [taka(declined), "declined"]
  ].map(([v, l]) => `<div class="stat"><b>${esc(v)}</b><span>${esc(l)}</span></div>`).join("") +
    (errors ? `<div class="stat"><b>${esc(errors)}</b><span>rejected with 4xx</span></div>` : "");

  const accounts = (cfg.accounts || []).map((a) => a.account_id);
  const charts = accounts.map((acct) => {
    const opening = (cfg.accounts.find((a) => a.account_id === acct) || {}).balance;
    const mine = ok.filter((r) => r.account_id === acct && r.response.balance_after != null).sort((a, b) => a.seq - b.seq);
    return balanceChart(acct, opening, mine);
  }).join("");
  $("#charts").innerHTML = charts || `<div class="empty">This night has no accounts.</div>`;

  const cap = snap.hold_capacity_per_hour ?? cfg.hold_capacity_per_hour ?? 0;
  const hours = Object.values(snap.capacity_used || {});
  $("#capacity").innerHTML = hours.length ? hours.map((h) => `<div class="meter"><b>${esc(h.used)} / ${esc(h.capacity)}</b> holds used, ${esc(h.label)} Dhaka
      <div class="bar" aria-hidden="true">${Array.from({ length: h.capacity }, (_, i) => `<i class="${i < h.used ? "used" : ""}"></i>`).join("")}</div></div>`).join("")
    : `<p class="muted">No holds yet, so every hour still has all ${esc(cap)} analyst slots.</p>`;

  const holds = snap.open_holds || [];
  $("#holds").innerHTML = holds.length ? holds.map((h) => `<li><b class="data">seq ${esc(h.seq)}</b> · ${esc(taka(h.amount))} reserved on ${esc(h.account)}, waiting for an analyst verdict</li>`).join("")
    : `<li class="muted">No open holds.</li>`;
  const freezes = ok.filter((r) => (r.response.actions || []).some((a) => a.type === "FREEZE"));
  $("#frozen").innerHTML = freezes.length ? freezes.map((r) => `<li><b class="data">${esc(r.account_id)}</b> frozen at seq ${esc(r.seq)} by ${esc((r.response.matched_rules || []).join(", "))}</li>`).join("")
    : `<li class="muted">No account is frozen.</li>`;
}
