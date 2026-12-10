"use strict";
/* The hero: Byte City at night, built from the night's real events.
   One tower per processed event (seq order). Height follows the amount; windows light in the
   decision's colour when the engine answers; holds and declines get a beacon. Click a tower to inspect. */

const SKY = { W: 1200, H: 340, ground: 300, rows: [] };
const DCOL = { APPROVE: "var(--c-approve)", HOLD: "var(--c-hold)", DECLINE: "var(--c-decline)", ACK: "var(--c-ack)", ERR: "var(--c-decline)" };

function seeded(n) { let x = Math.sin(n * 9301 + 49297) * 233280; return x - Math.floor(x); }

function backdrop() {
  // Distant city: decoration only, drawn from a fixed seed so it never changes.
  let out = "", x = 0, i = 0;
  while (x < SKY.W) {
    const w = 26 + seeded(i) * 44, h = 40 + seeded(i + 99) * 110;
    out += `<rect x="${x.toFixed(1)}" y="${(SKY.ground - h).toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" fill="var(--c-city)"/>`;
    x += w + 2; i += 1;
  }
  let stars = "";
  for (let k = 0; k < 70; k++) stars += `<circle cx="${(seeded(k + 7) * SKY.W).toFixed(1)}" cy="${(seeded(k + 300) * 170).toFixed(1)}" r="${(0.6 + seeded(k + 50) * 1.3).toFixed(2)}" fill="#fff" opacity="${(0.25 + seeded(k + 500) * 0.6).toFixed(2)}"/>`;
  return stars + out;
}

function buildSkyline(run) {
  const host = $("#sky");
  if (!host) return;
  const seen = new Set();
  SKY.rows = [...run.rows].filter((r) => (r.status === 200 || r.status === 422) && !seen.has(r.seq) && seen.add(r.seq)).sort((a, b) => a.seq - b.seq);
  const n = SKY.rows.length || 1;
  const left = 500, right = 1050;   // towers live right of the headline and left of the moon
  const slot = Math.min(110, (right - left) / n), start = left + ((right - left) - slot * n) / 2;
  const maxAmt = Math.max(1, ...SKY.rows.map((r) => r.amount || 0));
  const towers = SKY.rows.map((r, i) => {
    const money = MONEY_IN.has(r.type) || MONEY_OUT.has(r.type);
    const h = money ? 110 + 120 * Math.log10(1 + r.amount) / Math.log10(1 + maxAmt) : 60 + (i % 3) * 14;
    const w = Math.max(34, slot * 0.62), x = start + i * slot + (slot - w) / 2, y = SKY.ground - h;
    const cols = Math.max(2, Math.floor(w / 13)), rws = Math.max(2, Math.floor((h - 16) / 16));
    let win = "";
    for (let rr = 0; rr < rws; rr++) for (let cc = 0; cc < cols; cc++) {
      const wx = x + 6 + cc * ((w - 12) / cols), wy = y + 10 + rr * 16;
      win += `<rect class="win" x="${wx.toFixed(1)}" y="${wy.toFixed(1)}" width="${((w - 12) / cols - 4).toFixed(1)}" height="8" rx="1" data-o="${(0.35 + seeded(i * 97 + rr * 13 + cc) * 0.65).toFixed(2)}"/>`;
    }
    const label = `seq ${r.seq}, ${human(r.type)}${money ? ", " + taka(r.amount) : ""}, ${dhaka(r.ts)} Dhaka`;
    return `<g class="tower" id="tw-${r.seq}" tabindex="0" role="button" aria-label="${esc(label)}. Open the decision inspector">
      <title>${esc(label)}</title>
      <rect class="body" x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" rx="3"/>
      ${win}
      <circle class="beacon" cx="${(x + w / 2).toFixed(1)}" cy="${(y - 12).toFixed(1)}" r="7"/>
      <text class="tlabel" x="${(x + w / 2).toFixed(1)}" y="${SKY.ground + 16}" text-anchor="middle">${esc(r.seq)}</text><text class="tlabel t2" x="${(x + w / 2).toFixed(1)}" y="${SKY.ground + 32}" text-anchor="middle">${esc(dhaka(r.ts))}</text>
    </g>`;
  }).join("");
  host.innerHTML = `
    <defs>
      <linearGradient id="skyg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#120a2a"/><stop offset="0.7" stop-color="#2a1550"/><stop offset="1" stop-color="#4a1d5e"/></linearGradient>
      <radialGradient id="moong" cx="0.5" cy="0.5" r="0.5"><stop offset="0.55" stop-color="#ffe7c2"/><stop offset="1" stop-color="#ff9a3d" stop-opacity="0"/></radialGradient>
    </defs>
    <rect width="${SKY.W}" height="${SKY.H}" fill="url(#skyg)"/>
    <circle cx="1125" cy="62" r="46" fill="url(#moong)"/>
    ${backdrop()}
    <rect x="0" y="${SKY.ground}" width="${SKY.W}" height="${SKY.H - SKY.ground}" fill="#120a2a"/>
    <line x1="0" y1="${SKY.ground}" x2="${SKY.W}" y2="${SKY.ground}" stroke="var(--c-pink)" stroke-width="2" opacity="0.7"/>
    ${towers}`;
  $$("#sky .tower").forEach((g) => {
    const row = SKY.rows.find((r) => `tw-${r.seq}` === g.id);
    const open = () => openInspector(row, g);
    g.addEventListener("click", open);
    g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
  });
}

function skyAnswer(row) {
  const g = document.getElementById("tw-" + row.seq);
  if (!g || g.classList.contains("lit")) return;
  const d = decisionOf(row).cls, col = DCOL[d] || DCOL.ACK;
  g.classList.add("lit", "d-" + d);
  g.querySelectorAll(".win").forEach((w, k) => {
    w.style.transitionDelay = reduced() ? "0ms" : `${(k % 12) * 25}ms`;
    w.style.fill = col; w.style.opacity = w.dataset.o;
  });
  if (d === "HOLD" || d === "DECLINE" || d === "ERR") { const b = g.querySelector(".beacon"); b.style.fill = col; b.classList.add("on"); }
}

/* Numbers under the skyline, all read from the run and from /api/stats. */
function countUp(el, to, fmtFn) {
  if (reduced() || !isFinite(to)) { el.textContent = fmtFn(to); return; }
  const t0 = performance.now(), dur = 900;
  const tick = (t) => { const k = Math.min(1, (t - t0) / dur); el.textContent = fmtFn(Math.round(to * (1 - Math.pow(1 - k, 3)))); if (k < 1) requestAnimationFrame(tick); };
  requestAnimationFrame(tick);
}
function renderKpis(run) {
  const held = ((run.snapshot && run.snapshot.open_holds) || []).reduce((s, h) => s + h.amount, 0);
  const rules = new Set();
  run.rows.forEach((r) => {
    const rs = r.type === "SESSION_START" ? r.event.config && r.event.config.rules : r.type === "RULES_UPDATE" ? r.event.rules : null;
    ((rs && rs.rules) || []).forEach((x) => rules.add(x.text));
  });
  countUp($("#kMatch"), run.passed, (v) => `${v} / ${run.total}`);
  $("#kMatchL").textContent = run.total ? "answers match the organisers' expected answers" : "this file has no expected answers";
  countUp($("#kHeld"), held, (v) => fmt(v));
  countUp($("#kRules"), rules.size, (v) => String(v));
  countUp($("#kEvents"), run.rows.length, (v) => String(v));
}
