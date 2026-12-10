"use strict";
/* Night Replay: the arrival lane above the seq lane, joined by connectors.
   The steps come from the real send and answer times measured on the server. */

const RP = { steps: [], i: 0, timer: null, speed: 1, playing: false, run: null, drawn: [] };

function replayLoading(what) {
  stopPlay();
  $("#score").innerHTML = "";
  $("#lanes").innerHTML = `<div class="empty"><span class="spin"></span>Running ${esc(what)} through POST /decide…</div>`;
}
function replayError(msg) {
  stopPlay();
  $("#lanes").innerHTML = `<div class="error"><b>The night did not run.</b> ${esc(msg)}</div>`;
}

function cardHtml(row, id, lane) {
  const amt = MONEY_IN.has(row.type) || MONEY_OUT.has(row.type) ? `<span class="amt">${esc(taka(row.amount))}</span>` : "";
  const tick = row.match === null ? "" : row.match ? `<span class="tick ok">✓ matches expected</span>` : `<span class="tick bad">✗ differs from expected</span>`;
  const extra = lane === "a" ? `<span class="when">arrived #${row.arrival}</span>` : "";
  return `<button class="ev ghost" id="${id}" data-arrival="${row.arrival}" aria-label="seq ${esc(row.seq)} ${esc(row.type)}. Open the decision inspector">
    <span class="row1"><span class="seq">${esc(row.seq)}</span>${icon(row.type)}</span>
    <span class="type">${esc(human(row.type))}</span>
    <span class="when">${esc(dhaka(row.ts))} Dhaka</span>${extra}${amt}
    <span class="slotchip"><span class="chip WAIT">not sent yet</span></span>${tick}</button>`;
}

function renderReplay(run) {
  stopPlay();
  RP.run = run; RP.drawn = [];
  buildSkyline(run);
  const rows = run.rows, cfg = run.config || {};
  const score = run.total ? `<div class="big ${run.passed === run.total ? "ok" : "bad"}">${run.passed} / ${run.total}</div><div class="muted">answers match the expected ones</div>` : `<div class="muted">This file has no expected answers to check.</div>`;
  $("#score").innerHTML = score;

  const byArrival = [...rows].sort((a, b) => a.arrival - b.arrival);
  const accepted = new Map();
  byArrival.filter((r) => r.status === 200 || r.status === 422).forEach((r) => { if (!accepted.has(r.seq)) accepted.set(r.seq, r); });
  rows.forEach((r) => { r._dup = (r.status === 200 || r.status === 422) && accepted.get(r.seq) !== r; });
  const seqs = [...accepted.keys()].sort((a, b) => a - b);
  const slots = [];
  for (let s = seqs[0]; s <= seqs[seqs.length - 1]; s++) slots.push(accepted.has(s) ? { row: accepted.get(s) } : { gap: s });
  const order = [...accepted.values()].sort((a, b) => a.arrival - b.arrival);
  order.forEach((r) => { r._cross = order.some((o) => (o.arrival < r.arrival && o.seq > r.seq) || (o.arrival > r.arrival && o.seq < r.seq)); });

  const gapMs = cfg.gap_timeout_ms ?? 1500;
  $("#lanes").innerHTML = `
    <p class="lane-label"><b>Arrived</b> in the order the network delivered them</p>
    <div class="lane" id="laneA">${byArrival.map((r) => cardHtml(r, "a-" + r.arrival, "a")).join("")}</div>
    <div class="gapline" aria-hidden="true"></div>
    <div class="lane" id="laneS">${slots.map((s) => s.row ? cardHtml(s.row, "s-" + s.row.seq, "s")
      : `<div class="ev slot ghost" id="s-${s.gap}"><span class="seq">${s.gap}</span><span>gap given up after ${esc(gapMs)} ms</span></div>`).join("")}</div>
    <p class="lane-label under"><b>Processed</b> in seq order by the engine</p>
    <svg class="connect" id="connect" aria-hidden="true"></svg>`;
  $$("#lanes .ev[data-arrival]").forEach((el) => el.addEventListener("click", () => openInspector(rows.find((r) => r.arrival === Number(el.dataset.arrival)), el)));

  const steps = [];
  rows.forEach((r) => { steps.push({ t: r.sent_ms, kind: "arrive", r }); steps.push({ t: r.answered_ms, kind: "answer", r }); });
  steps.sort((a, b) => a.t - b.t || (a.kind === "arrive" ? -1 : 1));
  RP.steps = steps; RP.i = 0;
  updateProgress();
  play();
}

function setChip(el, row) { const c = el && el.querySelector(".slotchip"); if (c) c.innerHTML = chip(row); }

function applyStep(st) {
  const r = st.r, a = document.getElementById("a-" + r.arrival);
  if (st.kind === "arrive") {
    a.classList.remove("ghost");
    a.querySelector(".slotchip").innerHTML = `<span class="chip WAIT">waiting…</span>`;
    const lanes = $("#lanes"); if (a.offsetLeft + a.offsetWidth > lanes.scrollLeft + lanes.clientWidth) lanes.scrollLeft = a.offsetLeft - 40;
    return;
  }
  setChip(a, r);
  if (r._dup) {
    a.insertAdjacentHTML("beforeend", `<span class="badge">duplicate: same answer</span>`);
    RP.drawn.push({ r, dup: true }); drawConnectors();
    return;
  }
  if (r.status !== 200 && r.status !== 422) return;
  skyAnswer(r);
  const s = document.getElementById("s-" + r.seq);
  if (s) { s.classList.remove("ghost"); setChip(s, r); }
  $$("#laneS .slot.ghost").forEach((g) => { if (Number(g.id.slice(2)) < r.seq) g.classList.remove("ghost"); });
  RP.drawn.push({ r }); drawConnectors();
}

function drawConnectors() {
  const box = $("#lanes"), svg = $("#connect");
  if (!box || !svg) return;
  const b = box.getBoundingClientRect();
  svg.setAttribute("width", box.scrollWidth); svg.setAttribute("height", box.scrollHeight);
  svg.style.width = box.scrollWidth + "px"; svg.style.height = box.scrollHeight + "px";
  svg.innerHTML = RP.drawn.map(({ r, dup }) => {
    const a = document.getElementById("a-" + r.arrival), s = document.getElementById("s-" + r.seq);
    if (!a || !s) return "";
    const ra = a.getBoundingClientRect(), rs = s.getBoundingClientRect();
    const x1 = ra.left - b.left + box.scrollLeft + ra.width / 2, y1 = ra.bottom - b.top;
    const x2 = rs.left - b.left + box.scrollLeft + rs.width / 2, y2 = rs.top - b.top;
    const cls = dup ? "dup" : r._cross ? "cross" : "";
    return `<path class="${cls}" d="M${x1},${y1} C${x1},${y1 + 60} ${x2},${y2 - 60} ${x2},${y2}"/>`;
  }).join("");
}

function updateProgress() {
  $("#stepInfo").textContent = RP.steps.length ? `Step ${RP.i} of ${RP.steps.length}` : "";
  const btn = $("#playBtn");
  btn.setAttribute("aria-label", RP.playing ? "Pause" : "Play");
  btn.innerHTML = RP.playing ? '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="6" y="5" width="4" height="14" fill="currentColor"/><rect x="14" y="5" width="4" height="14" fill="currentColor"/></svg>'
    : '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4l13 8-13 8z" fill="currentColor"/></svg>';
}
function stepOnce() {
  if (RP.i >= RP.steps.length) { stopPlay(); return false; }
  applyStep(RP.steps[RP.i]); RP.i += 1; updateProgress();
  if (RP.i >= RP.steps.length) stopPlay();
  return true;
}
function play() {
  if (RP.i >= RP.steps.length) return;
  RP.playing = true; updateProgress();
  clearInterval(RP.timer);
  RP.timer = setInterval(stepOnce, reduced() ? 60 : 650 / RP.speed);
}
function stopPlay() { RP.playing = false; clearInterval(RP.timer); if ($("#playBtn")) updateProgress(); }
function restart() { if (RP.run) renderReplay(RP.run); }

function setupReplayControls() {
  $("#playBtn").addEventListener("click", () => (RP.playing ? stopPlay() : play()));
  $("#stepBtn").addEventListener("click", () => { stopPlay(); stepOnce(); });
  $("#restartBtn").addEventListener("click", restart);
  $("#speed").addEventListener("change", (e) => { RP.speed = Number(e.target.value); if (RP.playing) play(); });
  window.addEventListener("resize", drawConnectors);
}
