"use strict";
/* Decision Inspector: the side drawer for one event. */

let lastFocus = null;

function setupInspector() {
  $("#closeInspector").addEventListener("click", closeInspector);
  $("#scrim").addEventListener("click", closeInspector);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && $("#drawer").classList.contains("open")) closeInspector(); });
}
function closeInspector() {
  $("#drawer").classList.remove("open"); $("#scrim").classList.remove("open");
  $$(".ev.sel").forEach((x) => x.classList.remove("sel"));
  if (lastFocus) lastFocus.focus();
}

function ledgerStrip(row) {
  const b = row.response, t = row.type;
  if (row.status !== 200 || b.balance_after == null) return "";
  const amt = row.amount || 0, after = b.balance_after;
  let before = after, effect = "Nothing moves";
  if (MONEY_IN.has(t)) { before = after - amt; effect = `Credited +${fmt(amt)}`; }
  else if (b.decision === "HOLD") { before = after + amt; effect = `Hold reserves ${fmt(amt)} for an analyst`; }
  else if (b.decision === "APPROVE") { before = after + amt; effect = (b.reason_codes || []).includes("HOLD_CAPACITY_EXCEEDED") ? `Analysts full, paid out −${fmt(amt)}` : `Paid out −${fmt(amt)}`; }
  else if (b.decision === "DECLINE") { effect = "Declined, nothing moves"; }
  const frozen = (b.actions || []).some((a) => a.type === "FREEZE");
  return `<section><h3>Money</h3><div class="strip">
      <div><span>Available before</span><b>${esc(fmt(before))}</b></div><span class="arrow" aria-hidden="true">→</span>
      <div><span>This event</span><b>${esc(effect)}</b></div><span class="arrow" aria-hidden="true">→</span>
      <div><span>Available after</span><b>${esc(fmt(after))}</b></div></div>
      ${frozen ? `<p class="bad"><b>Account ${esc(row.account_id)} is now frozen:</b> every later payment from it is declined.</p>` : ""}
      <p class="muted">Account ${esc(row.account_id)}, in Taka.</p></section>`;
}

function factUses(rules) {
  const uses = {};
  const walk = (c, id) => {
    if (c.all || c.any) (c.all || c.any).forEach((k) => walk(k, id));
    else if (c.not) walk(c.not, id);
    else if (c.fact) (uses[c.fact] = uses[c.fact] || []).push(`${id}: ${c.result ? "true" : "false"}`);
  };
  rules.filter((r) => r.reached).forEach((r) => walk(r.tree, r.id));
  return uses;
}

function openInspector(row, fromEl) {
  if (!row) return;
  lastFocus = fromEl || document.activeElement;
  $$(".ev.sel").forEach((x) => x.classList.remove("sel"));
  if (fromEl) fromEl.classList.add("sel");
  const b = row.response || {}, d = decisionOf(row);
  $("#inspTitle").textContent = `seq ${row.seq} · ${human(row.type)}`;
  $("#inspChip").innerHTML = chip(row);

  const explain = row.status >= 400 ? `Rejected with HTTP ${row.status} ${b.error}. ${row.status === 409 && b.error === "STALE_SEQ" ? "The night had already moved past this seq." : row.status === 409 ? "This seq already arrived with a different payload." : "The event was not accepted, so it changed nothing."}`
    : b.explanation || (d.label === "ACK" ? "Acknowledged. The event is recorded in the night's history and can feed later features." : "");
  const check = row.match === null ? "" : row.match ? `<p class="ok"><b>✓ Matches the expected answer</b> for this event.</p>`
    : `<div class="error"><b>Differs from the expected answer:</b><ul>${row.problems.map((p) => `<li>${esc(p)}</li>`).join("")}</ul></div>`;

  const rules = row.rules || [];
  const rulesHtml = rules.length ? rules.map((r) => {
    const state = !r.reached ? `<span class="muted">not reached: an earlier rule stopped checking</span>` : r.matched ? `<span class="chip ${esc(r.decision)}">matched → ${esc(r.decision)}</span>` : `<span class="muted">did not match</span>`;
    const outcome = [`${r.decision} as ${human(r.reason)}`, r.freeze ? "freeze" : "", r.stop ? "stop checking" : "keep checking"].filter(Boolean).join(", ");
    return `<div class="rulecard ${r.matched ? "hit" : ""}"><div class="outcome"><span class="data">${esc(r.id)}</span><span class="muted">priority ${esc(r.priority)}</span>${state}</div>
      <p class="rtext">${esc(r.text || "")}</p>${treeHtml(r.tree, true)}
      <details><summary>Compiled rule (${esc(outcome)})</summary><pre>${jsonHtml({ when: stripTrace(r.tree), decision: r.decision, reason: r.reason, freeze: r.freeze, stop: r.stop })}</pre></details></div>`;
  }).join("") : `<p class="muted">${row.status === 200 && b.facts ? "No rules are live, so the night's default applies." : "This event did not reach the rule engine."}</p>`;

  const facts = b.facts || {}, uses = factUses(rules);
  const factRows = Object.keys(facts).length ? `<table class="facts"><thead><tr><th>Fact</th><th>Value</th><th>Leaves that read it</th></tr></thead><tbody>${
    Object.entries(facts).map(([k, v]) => `<tr><td class="data">${esc(k)}</td><td class="data">${esc(v === null ? "missing (null)" : JSON.stringify(v))}</td><td>${esc((uses[k] || []).join(" · ") || "–")}</td></tr>`).join("")}</tbody></table>`
    : `<p class="muted">No facts: only events that reach the rule engine carry them.</p>`;

  $("#inspBody").innerHTML = `
    <section><p>${esc(explain)}</p>${check}</section>
    ${ledgerStrip(row)}
    <section><h3>Rules, in evaluation order</h3>${rulesHtml}</section>
    <section><h3>Facts the live rules read</h3>${factRows}</section>
    <section><h3>Request and response</h3><p class="muted">HTTP ${esc(row.status)} in ${esc(row.latency_ms)} ms.</p>
      <details open><summary>Show JSON</summary><div class="json2"><pre aria-label="Request JSON">${jsonHtml(row.event)}</pre><pre aria-label="Response JSON">${jsonHtml(b)}</pre></div></details></section>`;
  $("#drawer").classList.add("open"); $("#scrim").classList.add("open");
  $("#closeInspector").focus();
}

function stripTrace(c) {
  if (c.all) return { all: c.all.map(stripTrace) };
  if (c.any) return { any: c.any.map(stripTrace) };
  if (c.not) return { not: stripTrace(c.not) };
  const { result, seen, ...leaf } = c;
  return leaf;
}
