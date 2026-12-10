"use strict";
/* Rule Studio: English in, exact rule out, then judged on a real event of the current night. */

const ST = { rule: null, text: "", timer: null, touched: false };
const EXTRA = [
  ["Mule ring", "Decline it as mule activity and freeze the account if the number of different accounts that sent transfers to the same payee account in the 60 minutes before this one, this one also counts, is 3 or more. Don't check any further rules."],
  ["Scam memo", "If either the memo contains any of these, ignoring case: \"lottery\", \"prize\", \"bonus\" or the payee's name is one of \"Rakib Traders\", \"Lucky Shop\", then hold it as a social engineering scam, and keep checking the rest."],
  ["Undefined window", "If the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 45 minutes before this one is 2 or more, hold it for the analysts as mule activity, and keep checking the rest."]
];
const STAGES = ["English", "Parser", "Schema check", "Text cross-check", "Ready"];

function setupStudio() {
  $("#pipe").innerHTML = STAGES.map((s, i) => `<div class="stage" id="stage${i}"><b>${s}</b><span class="lat">–</span></div>`).join("");
  $("#compileBtn").addEventListener("click", compileRule);
  $("#tryBtn").addEventListener("click", tryOnEvent);
  $("#ruleText").addEventListener("input", () => { ST.touched = true; });
  $("#ruleText").addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) compileRule(); });
  studioRunChanged(null, true);
}

function studioRunChanged(run, quiet) {
  const fromNight = [];
  if (run) {
    const seen = new Set();
    run.rows.forEach((r) => {
      const rs = r.type === "SESSION_START" ? r.event.config && r.event.config.rules : r.type === "RULES_UPDATE" ? r.event.rules : null;
      ((rs && rs.rules) || []).forEach((x) => { if (x.text && !seen.has(x.text)) { seen.add(x.text); fromNight.push([`${x.id}, from seq ${r.seq}`, x.text]); } });
    });
  }
  const all = [...fromNight, ...EXTRA];
  $("#examples").innerHTML = all.map((x, i) => `<button type="button" data-i="${i}">${esc(x[0])}</button>`).join("");
  $$("#examples button").forEach((b) => b.addEventListener("click", () => { ST.touched = true; $("#ruleText").value = all[Number(b.dataset.i)][1]; compileRule(); }));
  if (!ST.touched && all.length) { $("#ruleText").value = all[0][1]; if (!quiet) compileRule(); }
  const evs = run ? run.rows.filter((r) => r.status === 200 && (MONEY_OUT.has(r.type) || MONEY_IN.has(r.type))) : [];
  $("#tryEvent").innerHTML = evs.length ? evs.map((r) => `<option value="${esc(r.seq)}">seq ${esc(r.seq)} · ${esc(human(r.type))} · ${esc(taka(r.amount))}</option>`).join("")
    : `<option value="">Run a night first</option>`;
  $("#tryOut").innerHTML = "";
}

function stage(i, cls, lat) {
  const el = $("#stage" + i); el.className = "stage " + (cls || "");
  el.querySelector(".lat").textContent = lat == null ? "–" : lat;
}

async function compileRule() {
  const text = $("#ruleText").value, out = $("#studioOut"), btn = $("#compileBtn");
  btn.disabled = true; ST.rule = null; $("#tryOut").innerHTML = "";
  STAGES.forEach((_, i) => stage(i, "", null));
  stage(0, "on", `${text.trim().split(/\s+/).filter(Boolean).length} words`); stage(1, "busy", "…");
  const started = performance.now();
  out.innerHTML = `<div class="empty"><span class="spin"></span>Compiling… <span id="elapsed">0.0 s</span></div>`;
  clearInterval(ST.timer);
  ST.timer = setInterval(() => {
    const s = (performance.now() - started) / 1000, el = $("#elapsed");
    if (el) el.textContent = `${s.toFixed(1)} s${s > 4 ? " · slower than usual, still working" : ""}`;
  }, 100);
  try {
    const { status, json } = await api("/api/compile", { text });
    if (status === 429) { stage(1, "fail", "rate limited"); out.innerHTML = `<div class="error"><b>Too many compiles from this address.</b> ${esc(json && json.error)}</div>`; return; }
    if (!json) { stage(1, "fail", `HTTP ${status}`); out.innerHTML = `<div class="error">The server answered HTTP ${esc(status)} without a result. Try again.</div>`; return; }
    const st = json.stages || {};
    if (!json.ok) {
      stage(1, "fail", `${st.parse_ms ?? "?"} ms`);
      out.innerHTML = `<div class="error"><b>${esc(json.error)}</b><p>Say the outcome (approve, hold or decline), the reason, and each condition the way the desk would.</p></div>`;
      return;
    }
    stage(1, "on", `${st.parse_ms} ms${json.cached ? " (cached)" : ""}`);
    const schemaBad = (json.problems || []).some((p) => !json.checks.some((c) => c.what === p));
    stage(2, schemaBad ? "fail" : "on", `${st.schema_ms} ms`);
    const checkBad = json.checks.some((c) => !c.ok);
    stage(3, checkBad ? "fail" : "on", `${st.check_ms} ms`);
    stage(4, json.problems.length ? "fail" : "on", json.problems.length ? `${json.problems.length} problem${json.problems.length > 1 ? "s" : ""}` : "ok");
    ST.rule = json.rule; ST.text = text;
    const r = json.rule;
    out.innerHTML = `
      <p class="outcome"><span class="chip ${esc(r.decision)}">${esc(r.decision)}</span> as ${esc(human(r.reason))}
        ${r.freeze ? '<span class="chip DECLINE">FREEZE</span>' : ""}<span class="chip ACK">${r.stop ? "STOP after match" : "keep checking"}</span></p>
      ${treeHtml(r.when, false)}
      <h3 style="margin-top:16px">Text cross-check</h3>
      <ul class="checks">${json.checks.map((c) => `<li class="${c.ok ? "ok" : "bad"}">${esc(c.what)} ${c.ok ? "✓" : "✗"}</li>`).join("")}</ul>
      <p class="muted">Facts this rule reads: ${json.facts_read.length ? json.facts_read.map((f) => `<span class="data">${esc(f)}</span>`).join(", ") : "only fields of the event itself"}</p>
      <details><summary>The exact rule as JSON</summary><pre>${jsonHtml(r)}</pre></details>`;
  } catch (e) {
    stage(1, "fail", "no answer");
    out.innerHTML = `<div class="error">The service did not answer within 20 seconds. Check the status bar, then press Compile again.</div>`;
  } finally { clearInterval(ST.timer); btn.disabled = false; }
}

async function tryOnEvent() {
  const out = $("#tryOut");
  if (!NW.current) { out.innerHTML = `<p class="muted">Run a night first, then pick one of its events.</p>`; return; }
  if (!ST.rule) { out.innerHTML = `<p class="muted">Compile a rule first.</p>`; return; }
  const seq = Number($("#tryEvent").value);
  out.innerHTML = `<p><span class="spin"></span>Judging seq ${esc(seq)}…</p>`;
  try {
    const { status, json } = await api("/api/try-rule", { session_id: NW.current.session_id, seq, rule_text: ST.text });
    if (status === 404) { out.innerHTML = `<div class="error">${esc(json && json.error)} On serverless hosting a night can live on another instance; run the night again and retry.</div>`; return; }
    if (!json || !json.ok) { out.innerHTML = `<div class="error">${esc((json && json.error) || `HTTP ${status}`)}</div>`; return; }
    const verdict = json.matched ? `<p class="outcome">This rule would match seq ${esc(json.seq)}: <span class="chip ${esc(json.would.decision)}">${esc(json.would.decision)}</span> as ${esc(human(json.would.reason))}${json.would.freeze ? " and freeze the account" : ""}.</p>`
      : `<p class="outcome">This rule would not match seq ${esc(json.seq)}.</p>`;
    out.innerHTML = verdict + treeHtml(json.tree, true) + `<p class="muted">Values come from the engine's own resolver, with the history as it stood when seq ${esc(json.seq)} was decided. The night is not changed.</p>`;
  } catch (e) {
    out.innerHTML = `<div class="error">The service did not answer. Try again.</div>`;
  }
}
