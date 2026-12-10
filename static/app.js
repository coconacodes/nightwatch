"use strict";
/* Shared helpers, header, status bar and start-up. Every value shown comes from the server.
   All data is escaped with esc() before it goes into markup. */

const NW = { runs: [], current: null };
const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (n) => Number(n).toLocaleString("en-US");
const taka = (n) => `${fmt(n)} Taka`;
const human = (s) => String(s || "").toLowerCase().replace(/_/g, " ");
const reduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const MONEY_IN = new Set(["SALARY_CREDIT", "REMITTANCE_IN"]);
const MONEY_OUT = new Set(["TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"]);
const OPWORD = { eq: "is", neq: "is not", gt: ">", gte: "≥", lt: "<", lte: "≤", in: "is one of", not_in: "is none of", contains_any: "contains any of", is_missing: "is missing" };

function dhaka(ts) {
  if (!ts) return "";
  const d = new Date(ts);
  return isNaN(d) ? "" : d.toLocaleTimeString("en-GB", { timeZone: "Asia/Dhaka", hour: "2-digit", minute: "2-digit" });
}

async function api(url, body) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 20000);
  try {
    const opts = body === undefined ? { signal: ctrl.signal }
      : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal: ctrl.signal };
    const r = await fetch(url, opts);
    let json = null;
    try { json = await r.json(); } catch (e) { json = null; }
    return { status: r.status, json };
  } finally { clearTimeout(timer); }
}

function decisionOf(row) {
  if (row.status >= 400) return { cls: "ERR", label: (row.response && row.response.error) || `HTTP ${row.status}` };
  const d = row.response.decision || "ACK";
  return { cls: d, label: d };
}
const chip = (row) => { const d = decisionOf(row); return `<span class="chip ${esc(d.cls)}">${esc(d.label)}</span>`; };

/* Small geometric icons, drawn here. Static strings, no data inside. */
const ICONS = {
  SESSION_START: '<circle cx="12" cy="12" r="8" fill="none" stroke="currentColor" stroke-width="2"/><path d="M10 8l6 4-6 4z" fill="currentColor"/>',
  SESSION_END: '<circle cx="12" cy="12" r="8" fill="none" stroke="currentColor" stroke-width="2"/><rect x="9" y="9" width="6" height="6" fill="currentColor"/>',
  LOGIN: '<circle cx="8" cy="12" r="4" fill="none" stroke="currentColor" stroke-width="2"/><path d="M12 12h9M18 12v3M21 12v3" stroke="currentColor" stroke-width="2" fill="none"/>',
  SIM_SWAP: '<path d="M7 3h7l4 4v14H7z" fill="none" stroke="currentColor" stroke-width="2"/><rect x="10" y="11" width="5" height="6" fill="currentColor"/>',
  TRANSFER: '<path d="M3 12h15M13 6l6 6-6 6" fill="none" stroke="currentColor" stroke-width="2.4"/>',
  CARD_TXN: '<rect x="3" y="6" width="18" height="12" rx="2" fill="none" stroke="currentColor" stroke-width="2"/><path d="M3 10h18" stroke="currentColor" stroke-width="2"/>',
  MFS_CASHOUT: '<rect x="7" y="3" width="10" height="18" rx="2" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="12" cy="17" r="1.4" fill="currentColor"/>',
  BILL_PAY: '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2z" fill="none" stroke="currentColor" stroke-width="2"/><path d="M9 8h6M9 12h6" stroke="currentColor" stroke-width="2"/>',
  IN: '<path d="M12 3v15M6 12l6 6 6-6" fill="none" stroke="currentColor" stroke-width="2.4"/>',
  RULES_UPDATE: '<path d="M5 6h14M5 12h14M5 18h9" stroke="currentColor" stroke-width="2.4"/>',
  VERDICT: '<path d="M12 3l8 3v6c0 5-4 8-8 9-4-1-8-4-8-9V6z" fill="none" stroke="currentColor" stroke-width="2"/><path d="M8 12l3 3 5-6" fill="none" stroke="currentColor" stroke-width="2"/>',
  OTHER: '<circle cx="12" cy="12" r="5" fill="currentColor"/>'
};
function icon(type) {
  const t = String(type || "");
  const key = ICONS[t] ? t : MONEY_IN.has(t) ? "IN" : t.includes("VERDICT") ? "VERDICT" : "OTHER";
  return `<svg class="ico" viewBox="0 0 24 24" aria-hidden="true">${ICONS[key]}</svg>`;
}

/* JSON with colours. The text is escaped first; spans are added around escaped tokens only. */
function jsonHtml(obj) {
  return esc(JSON.stringify(obj, null, 2)).replace(
    /(&quot;(?:[^&]|&(?!quot;))*?&quot;)(\s*:)?|\b(true|false|null)\b|(-?\d+(?:\.\d+)?)/g,
    (m, str, colon, lit, num) => str ? (colon ? `<span class="k">${str}</span>${colon}` : `<span class="s">${str}</span>`)
      : lit ? `<span class="b">${lit}</span>` : `<span class="n">${num}</span>`);
}

/* A compiled condition as nested boxes. With traced=true each leaf shows the value seen and its result. */
function treeHtml(c, traced) {
  const res = (x) => traced ? `<span class="res ${x ? "t" : "f"}">${x ? "true" : "false"}</span>` : "";
  if (c.all || c.any) {
    const key = c.all ? "all" : "any", kids = c[key];
    const label = key === "all" ? "All of these" : "Any one of these";
    const body = kids.length ? kids.map((k) => treeHtml(k, traced)).join("") : `<div class="muted">(empty: ${key === "all" ? "always true" : "never true"})</div>`;
    return `<div class="grp ${key}"><span class="gl">${label}</span> ${res(c.result)}${body}</div>`;
  }
  if (c.not) return `<div class="grp not"><span class="gl">It is not the case that</span> ${res(c.result)}${treeHtml(c.not, traced)}</div>`;
  const unknown = !/^(f\.|event\.|account\.|txn\.|counterparty\.)/.test(c.fact || "") || String(c.fact).startsWith("unknown.");
  const val = c.op === "is_missing" ? "" : `<span class="v">${esc(JSON.stringify(c.value))}</span>`;
  const seen = traced && "seen" in c ? `<span class="seen">saw <span class="v">${esc(c.seen === undefined || c.seen === null ? "missing" : JSON.stringify(c.seen))}</span></span>` : "";
  return `<div class="leaf"><span class="f">${esc(c.fact)}</span><span>${esc(OPWORD[c.op] || c.op)}</span>${val}${seen}${res(c.result)}${unknown ? '<span class="bad">not in the keyword table, so it reads as missing</span>' : ""}</div>`;
}

/* ------------------------------------------------------------ runs */
function addRun(run) {
  NW.runs.unshift({ ...run, label: `${run.night || "Night"} · ${run.session_id} · ${new Date().toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit" })}` });
  const sel = $("#picker");
  sel.innerHTML = NW.runs.map((r, i) => `<option value="${i}">${esc(r.label)}</option>`).join("");
  sel.value = "0";
  showRun(NW.runs[0]);
}
function showRun(run) {
  NW.current = run;
  renderReplay(run);
  renderLedger(run);
  renderKpis(run);
  renderStory(run);
  studioRunChanged(run);
}

async function runNight(body, what) {
  const btn = $("#runBtn");
  btn.disabled = true;
  replayLoading(what);
  try {
    const { status, json } = await api("/api/demo/replay", body);
    if (status !== 200 || !json || !json.ok) { replayError((json && json.error) || `The server answered HTTP ${status}.`); return; }
    addRun(json);
  } catch (e) {
    replayError("The service did not answer within 20 seconds. Check the status bar, then run the night again.");
  } finally { btn.disabled = false; }
}

function setupDrop() {
  const zone = $("#drop"), input = $("#file");
  const take = async (file) => {
    if (!file) return;
    let night;
    try { night = JSON.parse(await file.text()); } catch (e) { replayError(`${file.name} is not valid JSON.`); return; }
    runNight(night, file.name);
  };
  zone.addEventListener("click", () => input.click());
  zone.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); } });
  input.addEventListener("change", () => take(input.files[0]));
  zone.addEventListener("dragover", (e) => { e.preventDefault(); zone.classList.add("over"); });
  zone.addEventListener("dragleave", () => zone.classList.remove("over"));
  zone.addEventListener("drop", (e) => { e.preventDefault(); zone.classList.remove("over"); take(e.dataTransfer.files[0]); });
}

/* ------------------------------------------------------------ status bar */
async function pollStats() {
  try {
    const [h, s] = await Promise.all([api("/health"), api("/api/stats")]);
    const up = h.status === 200 && h.json && h.json.status === "ok";
    $("#sbDot").className = "dot " + (up ? "up" : "down");
    $("#sbHealth").textContent = up ? "Service up" : "Service not answering";
    if (s.json) {
      $("#sbSessions").textContent = s.json.sessions;
      $("#sbDemo").textContent = s.json.demo_sessions;
      if (s.json.p95_ms != null) $("#kLat").textContent = `${s.json.p95_ms} ms`;
      $("#sbLat").textContent = s.json.p50_ms == null ? "no requests yet" : `p50 ${s.json.p50_ms} ms · p95 ${s.json.p95_ms} ms (last ${s.json.decide_requests})`;
    }
  } catch (e) {
    $("#sbDot").className = "dot down"; $("#sbHealth").textContent = "Service not answering";
  }
}

/* ------------------------------------------------------------ tabs */
function setupTabs() {
  const tabs = $$('[role="tab"]');
  const pick = (t) => {
    tabs.forEach((x) => { const on = x === t; x.setAttribute("aria-selected", on); x.tabIndex = on ? 0 : -1; $("#" + x.getAttribute("aria-controls")).hidden = !on; });
  };
  tabs.forEach((t, i) => {
    t.addEventListener("click", () => pick(t));
    t.addEventListener("keydown", (e) => {
      if (e.key === "ArrowRight" || e.key === "ArrowLeft") { const n = tabs[(i + (e.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length]; pick(n); n.focus(); }
    });
  });
}

window.addEventListener("DOMContentLoaded", () => {
  setupTabs();
  setupDrop();
  setupReplayControls();
  setupInspector();
  setupStudio();
  $("#runBtn").addEventListener("click", () => runNight({ builtin: "night0" }, "Night 0"));
  $("#picker").addEventListener("change", (e) => showRun(NW.runs[Number(e.target.value)]));
  pollStats(); setInterval(pollStats, 5000);
  runNight({ builtin: "night0" }, "Night 0");
});
