import { createClient, createAccount, generatePrivateKey, abi } from "genlayer-js";
import { studionet } from "genlayer-js/chains";
// Studio refuses a write without a fee distribution: writes go through genlayer-js 2 with a fee estimate.
import { createClient as createWriter, createAccount as createAccountW, encodeExternalMessageFeeParams } from "genlayer-js-studio";
import { studionet as studionetW } from "genlayer-js-studio/chains";
import { TRY_ADDRESS, EXPLORER } from "./config.js";

const ADDRESS = new URLSearchParams(location.search).get("contract") || TRY_ADDRESS;
// Fees, as tools/studio.py does: a write that posts the contract's own finality message (strike, confirm,
// close, remark) needs Studio's simulated estimate, which includes that message's allocation; without it
// Studio cannot run the validators. A withdrawal carries an allocation for the transfer to the caller.
const POSTS_MESSAGES = new Set(["strike", "confirm", "close", "remark", "rule", "rule_appeal", "remark_claim"]);
const PAYOUT_GAS = 100000n, PAYOUT_GAS_PRICE = 1000000000n;
async function studioFees(who, functionName, args, value) {
  let e = null;
  if (functionName === "withdraw") {
    e = await who.client.estimateTransactionFees({ messageAllocations: [{ messageType: 0, onAcceptance: false, recipient: who.address, budget: PAYOUT_GAS * PAYOUT_GAS_PRICE, feeParams: encodeExternalMessageFeeParams({ gasLimit: PAYOUT_GAS, maxGasPrice: PAYOUT_GAS_PRICE }) }] });
  } else if (POSTS_MESSAGES.has(functionName)) {
    for (let i = 0; i < 4 && !e; i++) {
      try { e = await who.client.estimateTransactionFeesForWrite({ address: ADDRESS, functionName, args, value: value || 0n }); }
      catch { await new Promise((r) => setTimeout(r, 4000)); }
    }
    if (!e) throw new Error("Could not get Studio's fee estimate for this step; nothing was sent. Try again in a moment.");
  } else {
    e = await who.client.estimateTransactionFees();
  }
  const f = { distribution: e.distribution, feeValue: e.feeValue };
  if (e.messageAllocations) f.messageAllocations = e.messageAllocations;
  return f;
}
const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = String(text); return n; };
const link = (href, text) => { const a = el("a", null, text); if (/^https?:\/\//i.test(href)) { a.href = href; a.target = "_blank"; a.rel = "noopener noreferrer nofollow"; } return a; };
const RPC = studionet.rpcUrls.default.http[0];
const reader = createClient({ chain: studionet });

function plain(v) {
  if (v instanceof Map) return Object.fromEntries([...v.entries()].map(([k, x]) => [k, plain(x)]));
  if (Array.isArray(v)) return v.map(plain);
  if (typeof v === "bigint") return Number(v) > Number.MAX_SAFE_INTEGER ? v.toString() : Number(v);
  if (v && typeof v === "object") return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, plain(x)]));
  return v;
}
let readQueue = Promise.resolve();
const read = (functionName, args = []) => {
  const p = readQueue.then(async () => {
    for (let i = 0; ; i++) {
      try { return plain(await reader.readContract({ address: ADDRESS, functionName, args })); }
      catch (e) { if (i >= 4 || !/rate limit/i.test(String(e?.message || e))) throw e; await new Promise((r) => setTimeout(r, 1500 * (i + 1))); }
    }
  });
  readQueue = p.catch(() => {});
  return p;
};
const short = (e) => String((e && (e.shortMessage || e.message)) || e).slice(0, 300);
const nowS = () => Math.floor(Date.now() / 1000);
const hhmm = (s) => new Date(s * 1000).toISOString().slice(11, 16) + " UTC";
const rel = (s) => { const d = s - nowS(); if (d <= 0) return "passed"; return d < 90 ? `in ${d} s` : `in ${Math.round(d / 60)} min`; };
function toWei(text) { const s = String(text).trim(); if (!/^\d+(\.\d{1,18})?$/.test(s)) return null; const [w, f = ""] = s.split("."); return BigInt(w) * 10n ** 18n + BigInt((f + "0".repeat(18)).slice(0, 18)); }
function toMicro(text) { const s = String(text).trim(); if (!/^\d+(\.\d{1,6})?$/.test(s)) return null; const [w, f = ""] = s.split("."); return BigInt(w) * 1000000n + BigInt((f + "000000").slice(0, 6)); }
const gen = (wei) => { const n = BigInt(wei || 0); const w = n / 10n ** 18n; const f = (n % 10n ** 18n).toString().padStart(18, "0").replace(/0+$/, ""); return `${w}${f ? "." + f : ""} GEN`; };
const shares = (micro) => { const n = BigInt(micro || 0); const f = (n % 1000000n).toString().padStart(6, "0"); return `${n / 1000000n}.${f}`; };

let T = null; // terms
const navText = (n) => { if (!T || !n) return "—"; const d = T.number_format.decimals; const s = String(n).padStart(d + 1, "0"); return `${s.slice(0, -d)}${T.number_format.decimal_separator}${s.slice(-d)}`; };
const t0s = () => Date.parse(T.t0.replace(" ", "T") + ":00Z") / 1000;
const P = () => T.period_minutes * 60;
const off = (k) => T.offsets_minutes[k] * 60;
function times(k) { const s = t0s() + k * P(); return { cut: s, pub: s + off("publish"), sc: s + off("strike_close"), co: s + off("confirm_open"), cc: s + off("confirm_close") }; }
function openDay() { const c = nowS(); if (c < t0s()) return 0; const k = Math.floor((c - t0s()) / P()) + 1; return k >= T.days ? -1 : k; }

// ---------------------------------------------------------------- accounts
const roles = { a: null, b: null };
const LABEL = { a: "Investor A", b: "Investor B" };
const store = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch {} } };
function tempAccount(role) {
  let key = store.get(`navdesk.temp.${role}`);
  if (!key) { key = generatePrivateKey(); store.set(`navdesk.temp.${role}`, key); }
  const account = createAccount(key);
  roles[role] = { client: createWriter({ chain: studionetW, account: createAccountW(key) }), address: account.address, role };
  $(`${role}-addr`).textContent = `Temporary: ${account.address}`;
  refreshBalances();
}
async function faucet(address) {
  const body = `{"jsonrpc":"2.0","id":1,"method":"sim_fundAccount","params":["${address}",20000000000000000000]}`;
  const j = await (await fetch(RPC, { method: "POST", headers: { "content-type": "application/json" }, body })).json();
  if (j.error) throw new Error(j.error.message || "faucet error");
}
async function refreshBalances() {
  for (const role of Object.keys(roles)) {
    const r = roles[role]; const box = $(`${role}-bal`);
    if (!r || !ADDRESS) { box.textContent = ""; continue; }
    try {
      const [bal, h] = await Promise.all([reader.getBalance({ address: r.address }), read("holdings", [r.address])]);
      box.textContent = `Wallet: ${gen(bal)}. Shares: ${shares(h.free)} free, ${shares(h.locked)} in a redemption. Credited by the contract: ${gen(h.claimable)}.`;
      if (BigInt(h.claimable) > 0n) { const b = el("button", "secondary", "Withdraw"); b.type = "button"; b.addEventListener("click", () => send(r, "withdraw", [0], 0n, `${LABEL[role]} withdraws ${gen(h.claimable)}`)); box.append(" ", b); }
    } catch {}
  }
}
const acctError = (m) => { $("acct-error").textContent = m; $("acct-error").hidden = !m; };
document.querySelectorAll("[data-temp]").forEach((b) => b.addEventListener("click", () => { acctError(""); tempAccount(b.dataset.temp); }));
document.querySelectorAll("[data-fund]").forEach((b) => b.addEventListener("click", async () => {
  const r = roles[b.dataset.fund]; acctError("");
  if (!r) return acctError(`Choose a temporary account for ${LABEL[b.dataset.fund]} first.`);
  b.disabled = true;
  try { await faucet(r.address); await new Promise((x) => setTimeout(x, 1500)); await refreshBalances(); } catch (e) { acctError(`Faucet: ${short(e)}`); }
  b.disabled = false;
}));

// ------------------------------------------------------- transaction life
const STEPS = [
  ["SENT", "Sent", "Signed in this browser and sent."], ["PENDING", "Queued", "Waiting for a leader."],
  ["PROPOSING", "Leader works", "One validator runs the step; for a reading it renders the notice now."],
  ["COMMITTING", "Validators check", "The others run it on their own, rendering the notice themselves, and vote."],
  ["REVEALING", "Votes revealed", "Votes are opened and counted."],
  ["ACCEPTED", "Accepted", "A majority agreed; the new state is recorded."],
  ["FINALIZED", "Finalized", "The appeal window has passed. A withdrawal's GEN reaches the wallet now."],
];
const ORDER = STEPS.map((s) => s[0]);
const BAD = { UNDETERMINED: "No majority was reached, so nothing changed. Send it again while the window is open.", CANCELED: "The transaction was cancelled. Nothing changed.", LEADER_TIMEOUT: "The leader did not answer in time; check the explorer before trying again.", VALIDATORS_TIMEOUT: "The validators did not answer in time; check the explorer before trying again." };
const statusOf = (tx) => String(tx?.statusName ?? tx?.status_name ?? "").toUpperCase();
function drawSteps(cur, failed) {
  const ol = $("steps"); ol.replaceChildren(); const at = ORDER.indexOf(cur);
  STEPS.forEach(([key, title, help], i) => { const li = el("li"); li.className = failed && i >= Math.max(at, 0) ? (i === Math.max(at, 0) ? "failed" : "todo") : i < at ? "done" : i === at ? (key === "FINALIZED" ? "done" : "now") : "todo"; li.append(el("strong", null, title), el("span", null, help)); ol.append(li); });
}
function leaderAnswer(tx) {
  try {
    const lr = tx?.consensus_data?.leader_receipt; const r = (Array.isArray(lr) ? lr[0] : lr)?.result; if (!r) return null; const p = r.payload;
    if (r.status === "rollback") return { reverted: String(typeof p === "string" ? p : (p && p.readable) || "the call was refused") };
    if (p && Array.isArray(p.raw)) { const v = plain(abi.calldata.decode(new Uint8Array(p.raw))); return v && typeof v === "object" ? v : null; }
    return null;
  } catch { return null; }
}
const READ_WORDS = { FINAL: "a final NAV", CORRECTED: "a corrected NAV", SUSPENDED: "dealing suspended", ESTIMATED: "an estimate (decides nothing)", NONE: "no reading" };
function describe(fn, a) {
  if (fn === "subscribe") return `Accepted. Order ${a.order} on day ${a.day} (dealing date ${a.dealing_date}), cut-off ${a.cut_off} UTC: ${gen(a.amount)}.`;
  if (fn === "redeem") return `Accepted. Redemption ${a.order} on day ${a.day} (dealing date ${a.dealing_date}): ${shares(a.shares)} shares locked.`;
  if (fn === "strike" || fn === "confirm") return `Accepted. The validators read ${READ_WORDS[a.kind] || a.kind}${a.reason ? ` (${a.reason})` : ""}${a.nav ? `: NAV ${navText(a.nav)}` : ""}${a.prev ? ` (previously ${navText(a.prev)})` : ""}. Day ${a.day} is now ${a.status}.${a.note ? " " + a.note : ""}`;
  if (fn === "close") return `Accepted. Day ${a.day} is now ${a.status}${a.nav ? ` at NAV ${navText(a.nav)}` : ""}.`;
  if (fn === "settle_next") return `Accepted. Day ${a.day} settled (${a.status}${a.unfunded ? ", unfunded: redemptions returned whole" : ""}). Subscriptions ${gen(a.cost_total)}, redemptions ${gen(a.payout_total)}; pool ${gen(a.pool_before)} → ${gen(a.pool_after)}.`;
  if (fn === "withdraw") return `Accepted: ${gen(a.amount)} is on its way. It reaches the wallet when the transaction is finalized.`;
  if (fn === "deposit") return `Accepted: ${gen(a.credited)} credited for bonds (or to withdraw later).`;
  if (fn === "file_claim") return `Claim filed on day ${a.day}: the error notice corrects ${navText(a.prev)} to ${navText(a.new)}. ${a.no_texts ? "Filed again after a lapse: it is ruled on the policy and the notice alone." : `The manager may answer until ${a.answer_until} UTC.`} Rule from ${a.rule_from} until ${a.rule_until} UTC.`;
  if (fn === "rule" || fn === "rule_appeal") return a.ok === false ? `No ruling (${a.reason}): nothing is bound. ${a.note}.` : `The validators ruled ${a.verdict}: ${a.outcome}.${a.appeal_until ? ` One appeal is possible until ${a.appeal_until} UTC.` : ""}`;
  if (fn === "appeal") return `Appeal filed by the ${a.role}. Rule on it until ${a.rule_until} UTC.`;
  if (fn === "close_claim") return `Claim closed: ${a.outcome}${a.remediation ? `, compensation ${a.remediation}` : ""}. Claim bond to ${a.claim_bond_to}${a.appeal_bond_to ? `, appeal bond to ${a.appeal_bond_to}` : ""}.`;
  if (fn === "pay_owed") return `Paid owed claims on days ${(a.paid_days || []).join(", ") || "none"}; ${gen(a.moved_to_pool)} moved to the fund's pool; ${a.still_owed} claim(s) still owed.`;
  if (fn === "lapse" || fn === "lapse_appeal") return "Accepted: the deadline passed without a ruling.";
  return "Accepted by a majority of validators.";
}
let busy = false;
async function send(who, functionName, args, value, what) {
  if (busy) { $("life").hidden = false; $("life-note").textContent = "A transaction is already running; wait for it to finish."; return null; }
  busy = true;
  $("life").hidden = false; $("life-what").textContent = what; $("life-hash").replaceChildren(); $("life-note").textContent = "Signing in this browser…"; drawSteps("", false);
  $("life").scrollIntoView({ behavior: "smooth", block: "nearest" });
  let hash, err;
  let fees;
  try { fees = await studioFees(who, functionName, args, value); } catch (e) { drawSteps("SENT", true); $("life-note").textContent = short(e); busy = false; return null; }
  try { hash = await who.client.writeContract({ address: ADDRESS, functionName, args, value: value || 0n, fees }); } catch (e) { err = e; }
  if (err) { drawSteps("SENT", true); $("life-note").textContent = `The network did not confirm the send (${short(err)}). It may or may not have gone out, so this page does not resend it: press Refresh in a minute and look before trying again.`; busy = false; return null; }
  $("life-hash").append(el("span", null, "Transaction: "), el("code", null, hash), el("span", null, " · "), link(`${EXPLORER}/tx/${hash}`, "view on the explorer"));
  drawSteps("SENT", false);
  let last = "SENT", fin = null; const start = Date.now();
  while (Date.now() - start < 8 * 60 * 1000) {
    $("life-note").textContent = `Sent ${Math.round((Date.now() - start) / 1000)} s ago. An order or a withdrawal takes under a minute; a reading, where every validator renders the notice, one to three minutes.`;
    await new Promise((r) => setTimeout(r, 3000));
    let tx; try { tx = await reader.getTransaction({ hash }); } catch { continue; }
    const st = statusOf(tx); if (st && st !== last && ORDER.includes(st)) { last = st; drawSteps(st, false); }
    const noMaj = ["NO_MAJORITY", "MAJORITY_DISAGREE", "MAJORITY_TIMEOUT", "DETERMINISTIC_VIOLATION"].includes(String(tx?.resultName ?? tx?.result_name ?? "").toUpperCase());
    if ((st === "ACCEPTED" || st === "FINALIZED") && noMaj) { fin = { ok: false, st: "UNDETERMINED" }; break; }
    if (st === "ACCEPTED" || st === "FINALIZED") { fin = { ok: true, tx }; break; }
    if (BAD[st]) { fin = { ok: false, st }; break; }
  }
  busy = false;
  if (!fin) { $("life-note").textContent = "Not settled after eight minutes. It may still complete; press Refresh later."; return null; }
  if (!fin.ok) { drawSteps(last, true); $("life-note").textContent = BAD[fin.st]; refreshAll(); return null; }
  const a = leaderAnswer(fin.tx);
  if (a && a.reverted) { drawSteps("REVEALING", true); $("life-note").textContent = `The contract refused this step: ${a.reverted}`; }
  else if (a && a.ok === false && functionName === "file_claim") { drawSteps("REVEALING", true); $("life-note").textContent = `Not admitted (${a.reason}): ${a.error} Your bond stays credited.`; }
  else if (a && a.ok === false && (functionName === "rule" || functionName === "rule_appeal")) { $("life-note").textContent = describe(functionName, a); }
  else if (a && a.ok === false) { drawSteps("REVEALING", true); $("life-note").textContent = `The contract refused this step and credited ${gen(a.refunded || "0")} straight back (withdraw it any time): ${a.error}`; }
  else $("life-note").textContent = a ? describe(functionName, a) : "Accepted by a majority of validators.";
  refreshAll();
  return a;
}
const anyAccount = () => roles.a || roles.b;
const needAccount = () => { const r = anyAccount(); if (!r) { acctError("Choose a temporary account first (Accounts, above)."); return null; } return r; };

// ------------------------------------------------------------------ views
async function loadFund() {
  const box = $("fund"); box.replaceChildren();
  if (!ADDRESS) { box.textContent = "The try contract is being deployed; this page will point to it shortly."; return false; }
  try {
    T = await read("terms");
    const [pool, tot] = await Promise.all([read("pool"), read("totals")]);
    $("period").textContent = String(T.period_minutes);
    const dl = el("dl", "facts");
    const add = (k, v) => { dl.append(el("dt", null, k)); const dd = el("dd"); typeof v === "string" ? (dd.textContent = v) : dd.append(v); dl.append(dd); };
    add("Fund", `${T.fund_name}, ${T.class_name}`); add("ISIN", T.isin); add("Administrator", T.administrator);
    add("Price format", `${T.number_format.decimals} decimals, "${T.number_format.decimal_separator}" as the decimal mark, in ${T.currency_label}`);
    add("Cash pool", `${gen(pool.pool)} (floor ${gen(pool.floor)}; ${pool.release_allowed ? "the manager may release above the floor" : "release disabled on this contract"})`);
    add("Accounts add up", `${tot.adds_up && tot.shares_add_up ? "yes" : "NO"}: ${gen(tot.held)} held = locked subscriptions ${gen(tot.locked_subscriptions)} + pool ${gen(tot.pool)} + credited ${gen(tot.credited)}${tot.error_reserve !== undefined ? ` + error reserve ${gen(tot.error_reserve)} + bonds held ${gen(tot.bonds_held)}` : ""}; ${shares(tot.total_shares)} shares in issue.`);
    add("Contract", link(`${EXPLORER}/address/${ADDRESS}`, ADDRESS));
    box.append(dl);
    return true;
  } catch (e) { box.textContent = `Could not read the contract: ${short(e)}`; return false; }
}
function noticeUrl(k) { return T.url_template.replace("{k}", String(k)).replace("{date}", dateOf(k)); }
function dateOf(k) { const d = new Date(Date.parse(T.dealing_date_0 + "T00:00:00Z") + k * 86400000); return d.toISOString().slice(0, 10); }
function drawOpenDay() {
  const box = $("openday"); box.replaceChildren(); if (!T) return;
  const k = openDay(); if (k < 0) { box.textContent = "This contract has run through all its dealing days."; return; }
  const t = times(k);
  const p = el("p"); p.append(el("strong", null, `Day ${k}, dealing date ${dateOf(k)}`), el("span", null, ` · cut-off ${hhmm(t.cut)} (${rel(t.cut)}) · notice published ${hhmm(t.pub)} · first reading until ${hhmm(t.sc)} · correction window ${hhmm(t.co)}–${hhmm(t.cc)}`));
  const p2 = el("p", "small"); p2.append(el("span", null, "Its notice: "), link(noticeUrl(k), "administrator's page for this day"), el("span", null, ` (it shows "not yet published" until ${hhmm(t.pub)}). ${k % 8 === 3 ? "Special day: the notice shows an estimate until +5 min, then a final NAV; strike after +5 min." : k % 8 === 5 ? "Special day: the NAV is corrected at +10 min; click Read again after +10 min to see it re-priced." : k % 8 === 7 ? "Special day: dealing suspended, every order refunded." : "An ordinary day."} Avoid sending a reading in the minute around a switch: validators may render different versions of the page and then no majority is reached.`));
  box.append(p, p2);
}
const STATUS_WORDS = { OPEN: "waiting for the first reading", STRUCK: "struck, correction window", FINAL: "final", SUSPENDED: "suspended (refund)", CONFLICT: "contrary reading (refund)", UNDECIDED: "nothing decided in time (refund)" };
let daysGen = 0;
async function loadDays() {
  const box = $("days"); if (!T) return;
  const gen0 = ++daysGen; const frag = document.createDocumentFragment();
  let list; try { const head = await read("days_with_orders", [0, 1]); list = await read("days_with_orders", [Math.max(0, head.count - 12), 12]); } catch (e) { if (gen0 === daysGen) box.textContent = `Could not read the days: ${short(e)}`; return; }
  let nextTxt = "";
  try { const nx = await read("days_with_orders", [list.next_settle_index ?? 0, 1]); if (nx.days && nx.days.length) nextTxt = `Next to settle: day ${nx.days[0]}. Settle always handles the earliest unsettled day first.`; } catch {}
  const ks = list.days.slice().reverse();
  if (!ks.length) { if (gen0 === daysGen) box.textContent = "No orders yet. Place one on the open day."; return; }
  for (const k of ks) {
    let d; try { d = await read("day", [k]); } catch { continue; }
    const t = times(k); const card = el("div", "check");
    const head = el("p"); head.append(el("strong", null, `Day ${k} · ${dateOf(k)} · ${d.orders} order${d.orders === 1 ? "" : "s"} · ${STATUS_WORDS[d.status] || d.status}${d.settled ? " · settled" : ""}${d.unfunded ? " · unfunded" : ""}`));
    card.append(head);
    const facts = [];
    if (d.struck) facts.push(`struck at ${navText(d.struck.n1)}`);
    if (d.decided) facts.push(`decided ${d.decided.status}${d.decided.nav ? " at " + navText(d.decided.nav) : ""}${d.decided.why ? " (" + d.decided.why + ")" : ""}`);
    if (d.correction) facts.push(`corrected ${navText(d.correction.from)} → ${navText(d.correction.to)}`);
    if (d.status !== "OPEN" && d.status !== "STRUCK") facts.push(`finality marks: ${d.marks.decision ? "decision seen" : "waiting for the decision to finalize"}`);
    if (facts.length) card.append(el("p", "small", facts.join(" · ")));
    const acts = el("p"); const c = nowS(); const r = anyAccount();
    const btn = (label, fn, arg, what) => { const b = el("button", "secondary", label); b.type = "button"; b.addEventListener("click", () => { const w = needAccount(); if (w) send(w, fn, arg, 0n, what); }); acts.append(b, " "); };
    if (d.status === "OPEN" && c >= t.pub && c < t.sc) btn("First reading (strike)", "strike", [k], `Strike day ${k}: the validators read its notice`);
    if (d.status === "OPEN" && c < t.pub) acts.append(el("span", "small", `First reading opens ${hhmm(t.pub)} (${rel(t.pub)}). `));
    if (d.status === "STRUCK" && c >= t.co && c < t.cc) btn("Read again (correction window)", "confirm", [k], `Read day ${k}'s notice again in the correction window`);
    if ((d.status === "OPEN" && c >= t.sc) || (d.status === "STRUCK" && c >= t.cc)) btn("Close the day", "close", [k], `Close day ${k}`);
    if (d.status !== "OPEN" && d.status !== "STRUCK" && !d.settled && (!d.marks.decision || (d.struck && !d.marks.strike)) && r && d.decided && c - (d.decided.at || 0) > 180) btn("Re-post the finality mark", "remark", [k], `Re-post day ${k}'s finality marks`);
    if (acts.childNodes.length) card.append(acts);
    if (d.settlement) card.append(el("p", "small", `Settled: subscriptions ${gen(d.settlement.cost_total)}, redemptions ${gen(d.settlement.payout_total)}, pool ${gen(d.settlement.pool_before)} → ${gen(d.settlement.pool_after)}.`));
    card.append(link(noticeUrl(k), "the notice for this day"));
    frag.append(card);
  }
  if (nextTxt) frag.prepend(el("p", "small", nextTxt));
  if (gen0 === daysGen) box.replaceChildren(frag); // only the newest refresh draws, so two refreshes never stack
}
// ------------------------------------------------------------ error claims
let POL = null;
const CAUSE = { 0: "a stale bond price (the vendor's price was out before the valuation point)", 1: "a vendor's price revised the next day", 2: "a small correction (below the tolerance)", 4: "a stale exchange rate (the rate was out before the valuation point)", 6: "an exchange's closing price revised the next morning" };
function errorUrl(k) { return POL.error_url_template.replace("{k}", String(k)).replace("{date}", dateOf(k)); }
const claimWho = () => roles[$("claim-who").value];
async function fileClaim(k) {
  const w = claimWho(); if (!w) return acctError(`Choose a temporary account for ${LABEL[$("claim-who").value]} first (Accounts, above).`);
  const h = await read("holdings", [w.address]); const bond = BigInt(POL.claim_bond_wei);
  if (BigInt(h.claimable) < bond) { const r = await send(w, "deposit", [], bond - BigInt(h.claimable), `${LABEL[w.role]} deposits the claim bond`); if (!r) return; }
  await send(w, "file_claim", [k, $("claim-stmt").value.slice(0, 600)], 0n, `${LABEL[w.role]} files an error claim on day ${k}`);
}
async function appealClaim(k) {
  const w = claimWho(); if (!w) return acctError(`Choose a temporary account for ${LABEL[$("claim-who").value]} first (Accounts, above).`);
  const h = await read("holdings", [w.address]); const bond = BigInt(POL.appeal_bond_wei);
  if (BigInt(h.claimable) < bond) { const r = await send(w, "deposit", [], bond - BigInt(h.claimable), `${LABEL[w.role]} deposits the appeal bond`); if (!r) return; }
  await send(w, "appeal", [k, $("claim-stmt").value.slice(0, 600)], 0n, `${LABEL[w.role]} appeals the ruling on day ${k}`);
}
async function loadClaims() {
  const card = $("claims-card");
  try { POL = await read("error_policy"); } catch { POL = null; }
  if (!POL || !POL.enabled) { card.hidden = true; return; }
  card.hidden = false;
  const pol = $("policy"); pol.replaceChildren();
  const dl = el("dl", "facts"); const add = (k, v) => { dl.append(el("dt", null, k)); dl.append(el("dd", null, v)); };
  add("Tolerance", `${POL.tolerance_bps / 100}% of the NAV (a smaller correction is not admitted)`);
  add("Bonds", `claim ${gen(POL.claim_bond_wei)}, appeal ${gen(POL.appeal_bond_wei)}; finder's reward ${gen(POL.finder_reward_wei)}; de minimis ${gen(POL.de_minimis_wei)}`);
  add("Windows", `claim ${Math.round(POL.claim_window / 1440 * 10) / 10} days after settlement; manager's answer ${POL.response_window} min; ruling ${POL.ruling_window} min; appeal ${POL.appeal_window} min (the claimant alone in the first half); appeal ruling ${POL.appeal_ruling_window} min`);
  add("Error reserve", `${gen(POL.error_reserve)} (floor ${gen(POL.min_error_reserve_wei)}); locked while a day can still be claimed${POL.claimable_until_utc ? `, until ${POL.claimable_until_utc} UTC` : ""}`);
  add("Live and owed", `${POL.live_claims} live claim(s), ${POL.owed_claims} owed; owed to the fund's pool ${gen(POL.pool_due)}; bonds held ${gen(POL.bonds_held)}`);
  pol.append(dl, el("p", "small", "The policy, as the validators read it: " + POL.policy_text));
  $("btn-payowed").hidden = !(Number(POL.owed_claims) > 0 || BigInt(POL.pool_due) > 0n);
  // claimable days: scan the newest 50 days with orders
  const cb = $("claimable"); const frag = document.createDocumentFragment();
  try {
    const head = await read("days_with_orders", [0, 1]); const lst = await read("claimable", [Math.max(0, head.count - 50), 50]);
    const days = lst.days.filter((d) => Date.parse(d.claim_until.replace(" ", "T") + ":00Z") / 1000 > nowS()).reverse();
    if (!days.length) frag.append(el("p", "small", "No settled day can be claimed right now. Days with orders are seeded every day; or place your own order and settle it."));
    for (const d of days) {
      const row = el("div", "act");
      row.append(el("span", null, `Day ${d.k} (${d.date}), dealt at ${navText(d.nav)}, claimable until ${d.claim_until} UTC${d.lapses ? " (a claim lapsed: filed again, it is ruled without party texts)" : ""}. Its error notice: ${CAUSE[d.k % 8] || "no error notice for this day"}. `));
      row.append(link(errorUrl(d.k), "error notice"), " ");
      if (CAUSE[d.k % 8] && nowS() >= times(d.k).cc + 120) { const b = el("button", "secondary", "File a claim"); b.type = "button"; b.addEventListener("click", () => fileClaim(d.k)); row.append(b); }
      if (d.k % 8 === 1 || d.k % 8 === 6) row.append(el("span", "small", " A revision by the source after the valuation point is not an error under the policy: if the validators rule NOT_ERROR, the claim bond goes to the manager."));
      frag.append(row);
    }
  } catch (e) { frag.append(el("p", "small", `Could not read the claimable days: ${short(e)}`)); }
  cb.replaceChildren(frag);
  // claims
  const box = $("claims"); const f2 = document.createDocumentFragment();
  try {
    const head = await read("error_claims", [0, 1]); const lst = await read("error_claims", [Math.max(0, head.count - 12), 12]);
    if (!lst.claims.length) f2.append(el("p", "small", "No claims yet."));
    for (const row of lst.claims.slice().reverse()) {
      const c = await read("error_claim", [row.k]); const k = row.k; const now = nowS();
      const card = el("div", "check");
      card.append(el("p", null, ""));
      card.firstChild.append(el("strong", null, `Day ${k} · ${c.status}${c.first ? ` · first ruling ${c.ruling.verdict} (${c.first})` : ""}${c.appeal && c.appeal.verdict ? ` · appeal ${c.appeal.verdict}` : ""}${c.outcome ? ` · outcome ${c.outcome}` : ""}${c.remediation ? ` · ${c.remediation}` : ""}`));
      card.append(el("p", "small", `Corrects ${navText(c.prev)} to ${navText(c.new)}. Claimant ${c.claimant}.${c.lapses ? ` Lapsed ${c.lapses} time(s).` : ""}${c.none_count ? ` ${c.none_count} ruling(s) gave no answer (${(c.nones || []).slice(-1).map((n) => n.reason).join("")}).` : ""}`));
      if (c.statement) card.append(el("p", "small", `Claimant: “${c.statement}”`));
      if (c.answer) card.append(el("p", "small", `Manager: “${c.answer}”`));
      if (c.appeal && c.appeal.statement) card.append(el("p", "small", `Appeal by the ${c.appeal.role}: “${c.appeal.statement}”`));
      const acts = el("p"); const btn = (label, fn, what, val) => { const b = el("button", "secondary", label); b.type = "button"; b.addEventListener("click", () => { const w = claimWho() || needAccount(); if (w) send(w, fn, [k], val || 0n, what); }); acts.append(b, " "); };
      const resp = POL.response_window * 60, rw = POL.ruling_window * 60, aw = POL.appeal_window * 60, arw = POL.appeal_ruling_window * 60;
      if (c.status === "OPEN") {
        const from = c.filed_at + (c.no_texts || c.answered_at ? 0 : resp), end = c.filed_at + (c.no_texts ? 0 : resp) + rw;
        if (now < from) acts.append(el("span", "small", `The manager may answer until ${hhmm(from)}; rule from then (${rel(from)}). `));
        else if (now < end) btn("Rule (the validators judge the notice)", "rule", `Rule on the claim on day ${k}`);
        else btn("Lapse (no ruling by the deadline)", "lapse", `Lapse the claim on day ${k}`);
      }
      if (c.status === "RULED") {
        const ra = c.ruling.at, half = ra + aw / 2, end = ra + aw;
        const me = (claimWho() || {}).address || ""; const isClaimant = me.toLowerCase() === String(c.claimant).toLowerCase();
        if (now < end && c.first === "REMEDIATE") acts.append(el("span", "small", `Only the manager may appeal a payout, until ${hhmm(end)}. `));
        if (now < end && c.first !== "REMEDIATE" && now < half && !isClaimant) acts.append(el("span", "small", `The claimant alone may appeal until ${hhmm(half)}; then investors with a filled order that day, until ${hhmm(end)}. `));
        if (now < end && c.first !== "REMEDIATE" && (isClaimant || now >= half)) { const b = el("button", "secondary", "Appeal (with the statement above)"); b.type = "button"; b.addEventListener("click", () => appealClaim(k)); acts.append(b, el("span", "small", ` ${c.first === "REMEDIATE" ? "Only the manager may appeal a payout." : now < half ? `The claimant alone until ${hhmm(half)}; then investors with a filled order that day.` : "The claimant or an investor with a filled order that day."} Appeal window ends ${hhmm(end)} (${rel(end)}). `)); }
        if (now >= end && c.marks.ruling) btn("Close the claim", "close_claim", `Close the claim on day ${k}`);
      }
      if (c.status === "APPEALED") { if (now < c.appeal.at + arw) btn("Rule on the appeal", "rule_appeal", `Rule on the appeal on day ${k}`); else btn("Lapse the appeal", "lapse_appeal", `Lapse the appeal on day ${k}`); }
      if (c.status === "APPEAL_DECIDED" && c.marks.ruling && (!c.appeal.ruled_at || c.marks.appeal)) btn("Close the claim", "close_claim", `Close the claim on day ${k}`);
      if ((c.status === "RULED" || c.status === "APPEAL_DECIDED") && (!c.marks.ruling || (c.appeal && c.appeal.ruled_at && !c.marks.appeal))) {
        acts.append(el("span", "small", "Waiting for the ruling to be finalized (its finality mark). "));
        if (now - ((c.appeal && c.appeal.ruled_at) || c.ruling.at) > 180) btn("Re-post the finality mark", "remark_claim", `Re-post the finality mark for day ${k}`);
      }
      if (acts.childNodes.length) card.append(acts);
      if (c.status === "CLOSED" && c.outcome === "REMEDIATE") {
        try {
          const r = await read("remediation", [k, 0]);
          const tbl = el("table", "small"); const tr0 = el("tr"); ["Order", "Investor", "Side", "Owed", "Paid"].forEach((h) => tr0.append(el("th", null, h))); tbl.append(tr0);
          for (const ln of r.lines) { const tr = el("tr"); [ln.i, ln.who, ln.side === "S" ? "subscription" : "redemption", gen(ln.owed), ln.payable ? (r.remediation === "PAID" ? "yes" : "owed") : "no (de minimis)"].forEach((v) => tr.append(el("td", null, v))); tbl.append(tr); }
          card.append(tbl, el("p", "small", `Finder's reward ${gen(r.reward)} to ${r.reward_to}. Owed to the fund's pool: ${gen(r.pool_line)}. Investor tier ${gen(r.investor_tier)}: ${r.remediation}.`));
        } catch {}
      }
      card.append(link(errorUrl(k), "the error notice for this day"));
      f2.append(card);
    }
  } catch (e) { f2.append(el("p", "small", `Could not read the claims: ${short(e)}`)); }
  box.replaceChildren(f2);
}
$("btn-payowed").addEventListener("click", () => { const w = claimWho() || needAccount(); if (w) send(w, "pay_owed", [], 0n, "Pay owed compensation (investors first, then the fund)"); });
async function refreshAll() { if (await loadFund()) { drawOpenDay(); await loadDays(); await loadClaims(); } refreshBalances(); }
$("btn-refresh").addEventListener("click", refreshAll);
$("btn-settle").addEventListener("click", () => { const w = needAccount(); if (w) send(w, "settle_next", [], 0n, "Settle the earliest unsettled day with orders"); });
$("btn-sub").addEventListener("click", () => { const r = roles[$("who").value]; if (!r) return acctError(`Choose a temporary account for ${LABEL[$("who").value]} first.`); const v = toWei($("sub-amt").value); if (!v) return acctError("Enter an amount in test GEN, for example 2 or 1.5."); send(r, "subscribe", [], v, `${LABEL[r.role]} subscribes ${gen(v)} on day ${openDay()}`); });
$("btn-red").addEventListener("click", () => { const r = roles[$("who").value]; if (!r) return acctError(`Choose a temporary account for ${LABEL[$("who").value]} first.`); const m = toMicro($("red-amt").value); if (!m) return acctError("Enter shares with up to 6 decimals, for example 0.5."); send(r, "redeem", [m], 0n, `${LABEL[r.role]} redeems ${shares(m)} shares on day ${openDay()}`); });
for (const role of Object.keys(roles)) if (store.get(`navdesk.temp.${role}`)) tempAccount(role);
refreshAll();
setInterval(drawOpenDay, 15000);
setInterval(() => { if (!busy) refreshAll(); }, 60000);
