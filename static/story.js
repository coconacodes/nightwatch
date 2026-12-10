"use strict";
/* "What happened tonight": one plain-English line per event, written from the engine's own answers.
   Facts come from the response; the reasons are the leaves of the rule that matched. */

const FACT_WORDS = {
  "f.mins_since_sim_swap": "minutes since SIM swap", "counterparty.is_new": "payee never paid before",
  "f.failed_logins_45m": "failed logins in 45 min", "f.out_count_10m": "outgoing payments in 10 min",
  "event.amount": "amount", "txn.hour": "hour in Dhaka", "account.balance": "available balance",
  "counterparty.confirmed_fraud": "payee confirmed as fraud", "txn.geo_is_home": "in the home city",
  "f.senders_to_cp_60m": "different senders to this payee in 60 min", "f.small_card_10m": "small card payments in 10 min"
};
const factWords = (f) => FACT_WORDS[f] || String(f).replace(/^(f|event|txn|counterparty|account)\./, "").replace(/_/g, " ");

function trueLeaves(c, out = []) {
  if (c.all) c.all.forEach((k) => trueLeaves(k, out));
  else if (c.any) c.any.filter((k) => k.result).forEach((k) => trueLeaves(k, out));
  else if (c.not) out.push({ text: "a NOT group held" });
  else if (c.fact && c.result) out.push({ text: `${factWords(c.fact)} was ${c.seen === null || c.seen === undefined ? "missing" : JSON.stringify(c.seen)}` });
  return out;
}

function storyLine(r) {
  const e = r.event || {}, b = r.response || {}, d = decisionOf(r);
  if (r.status >= 400) return { d, text: `${human(r.type)} rejected: ${b.error}.` };
  if (r._dup) return { d, text: `Seq ${r.seq} arrived again and got the same answer as before.` };
  switch (r.type) {
    case "SESSION_START": {
      const c = e.config || {}, n = ((c.rules && c.rules.rules) || []).length;
      const accts = (c.accounts || []).map((a) => `${a.account_id} with ${taka(a.balance)}`).join(", ");
      return { d, text: `The night opened with ${n} rule${n === 1 ? "" : "s"} written in English and ${accts || "no accounts"}.` };
    }
    case "RULES_UPDATE": return { d, text: `The risk desk changed the rules. ${((e.rules && e.rules.rules) || []).length} rules now apply, compiled on the spot.` };
    case "LOGIN": return { d, text: `${e.success === false ? "Failed" : "Successful"} login by customer ${(e.customer && e.customer.id) || "?"}${e.device_id ? " on device " + e.device_id : ""}.` };
    case "SIM_SWAP": return { d, text: `Customer ${(e.customer && e.customer.id) || "?"} had their SIM swapped.` };
    case "SESSION_END": return { d, text: "The night closed." };
    default: break;
  }
  if (!(MONEY_IN.has(r.type) || MONEY_OUT.has(r.type))) return { d, text: `${human(r.type)} recorded.` };
  const to = e.counterparty && e.counterparty.name ? ` to ${e.counterparty.name}` : "";
  const verb = { APPROVE: "approved", HOLD: "held for an analyst", DECLINE: "declined" }[b.decision] || String(b.decision).toLowerCase();
  const hit = (r.rules || []).find((x) => x.matched);
  const why = hit ? ` by ${hit.id}: ${trueLeaves(hit.tree).map((l) => l.text).join(", ")}` : (b.reason_codes || []).filter((x) => x !== "NONE").length ? ` (${(b.reason_codes || []).map(human).join(", ")})` : ", no rule matched";
  const frozen = (b.actions || []).some((a) => a.type === "FREEZE") ? ` Account ${r.account_id} frozen.` : "";
  return { d, text: `${taka(r.amount)} ${human(r.type)}${to} ${verb}${why}.${frozen}` };
}

function renderStory(run) {
  const rows = [...run.rows].sort((a, b) => a.seq - b.seq || a.arrival - b.arrival);
  $("#story").innerHTML = rows.map((r) => {
    const { d, text } = storyLine(r);
    return `<li><time>${esc(dhaka(r.ts))}</time><span class="chip ${esc(d.cls)}">${esc(d.label)}</span><span>${esc(text)}</span>
      <button class="link" data-arrival="${r.arrival}" aria-label="Inspect seq ${esc(r.seq)}">Inspect</button></li>`;
  }).join("");
  $$("#story button[data-arrival]").forEach((b) => b.addEventListener("click", () => openInspector(run.rows.find((r) => r.arrival === Number(b.dataset.arrival)), b)));
}
