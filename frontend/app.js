"use strict";

const $ = (selector, root = document) => root.querySelector(selector);
const views = {
  overview: ["Overview", "Clarity in every transaction.", "A closer look at payment activity, risk signals, and the decisions that matter."],
  transactions: ["Transactions", "Every payment. In perspective.", "Inspect synthetic payments, trace risk signals, and understand each decision."],
  receipts: ["Payment receipts", "Received. Then decided.", "Track durable submissions and automatic recovery while scoring is unavailable."],
  cases: ["Case review", "Your judgment makes the difference.", "Review flagged activity and record a considered resolution."],
  rules: ["Detection rules", "A policy for every possibility.", "Inspect the rules behind the engine and create focused detection policies."],
  audit: ["Audit trail", "Decisions you can account for.", "Follow the local event history and verify its recorded integrity."],
  network: ["Entity network", "The bigger picture is connected.", "Explore recorded card–device relationships and their transaction counts."]
};
const state = { view: "overview", key: "", transactions: [], request: 0, editingRule: null };
const merchantCategories = { "5411": "Grocery stores / supermarkets", "7995": "Betting / gambling", "6051": "Quasi-cash / non-financial institutions", "6011": "Automated cash disbursements (ATM)" };
const paymentChannels = { POS: "Point of sale — in-person payment", ECOM: "E-commerce — online payment", ATM: "Automated teller machine", UPI: "Unified Payments Interface — account-to-account payment" };
const decisionMeanings = {
  approve: "0–199: low risk under the current policy; recommend allowing the payment.",
  step_up: "200–599: recommend additional identity verification. This demo sends no OTP.",
  review: "600–799: create an investigation case for human review.",
  decline: "800–1,000, or a blocking rule: recommend rejecting the payment and create a case. No real payment is blocked.",
  open: "Investigation created, awaiting an analyst decision.",
  escalated: "More investigation or specialist review is needed; the case remains unresolved.",
  confirmed_fraud: "Analyst concluded that the flagged activity is fraudulent. Final resolution.",
  false_positive: "Analyst concluded that the flagged activity is legitimate. Final resolution."
};
const number = new Intl.NumberFormat("en-IN");
const money = (value, currency = "INR") => {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
  try { return new Intl.NumberFormat("en-IN", { style: "currency", currency, maximumFractionDigits: 2 }).format(Number(value)); }
  catch { return `${number.format(Number(value))} ${currency}`; }
};
const display = value => value === null || value === undefined || value === "" ? "—" : String(value);
const numeric = value => value === null || value === undefined || !Number.isFinite(Number(value)) ? "—" : number.format(Number(value));
const date = value => {
  if (!value) return "Not recorded";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? String(value) : parsed.toLocaleString("en-IN", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
};
const list = data => Array.isArray(data) ? data : Array.isArray(data?.items) ? data.items : [];
const transactionOf = row => row.transaction || row;
const decisionOf = row => row.decision || row.transaction?.decision || {};
const actionOf = row => String(decisionOf(row).action || row.action || "unknown").toLowerCase();
const idOf = row => row.id || row.transaction_id;
const prettify = value => String(value || "Unknown").replaceAll("_", " ").replace(/\b\w/g, c => c.toUpperCase());

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = String(text);
  return node;
}
function empty(target, title, description, action) {
  const box = el("div", "empty-state");
  box.append(el("strong", "", title), el("p", "", description));
  if (action) {
    const button = el("button", "button secondary", action.label);
    button.type = "button";
    button.addEventListener("click", action.run);
    box.append(button);
  }
  target.replaceChildren(box);
}
function loading(target) { target.replaceChildren(el("div", "loading-state", "Loading recorded data…")); }
function toast(message, error = false) {
  const node = $("#toast");
  node.textContent = message;
  node.classList.toggle("error", error);
  node.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { node.hidden = true; }, error ? 9000 : 5500);
}
function showError(error) {
  const banner = $("#error-banner");
  banner.replaceChildren(document.createTextNode(error.message || "The request could not be completed."));
  const button = el("button", "table-action", "Connection settings ↗");
  button.addEventListener("click", () => $("#connection-dialog").showModal());
  banner.append(button);
  banner.hidden = false;
}
async function api(path, options = {}) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 20000);
  const headers = { Accept: "application/json" };
  if (state.key) headers["X-API-Key"] = state.key;
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  try {
    const base = state.key ? "/api/v1" : "/demo/api/v1";
    const response = await fetch(`${base}${path}`, { ...options, headers, signal: controller.signal, body: options.body === undefined ? undefined : JSON.stringify(options.body) });
    const contentType = response.headers.get("content-type") || "";
    const data = contentType.includes("json") ? await response.json() : null;
    if (!response.ok) {
      let detail = data?.detail || data?.message;
      if (Array.isArray(detail)) detail = detail.map(item => `${(item.loc || []).join(".")}: ${item.msg}`).join("; ");
      if (typeof detail === "object") detail = JSON.stringify(detail);
      if (response.status === 401 || response.status === 403) throw new Error("Customer submissions require a valid API key in connection settings. Clear the key to return to the public dataset demo.");
      throw new Error(detail || `API request failed (${response.status}).`);
    }
    if (data === null) throw new Error("The server did not return JSON. Start the FastAPI backend and open its served frontend.");
    $("#connection-indicator").className = "status-dot connected";
    return data;
  } catch (error) {
    $("#connection-indicator").className = "status-dot failed";
    if (error.name === "AbortError") throw new Error("The API request timed out. Check the local backend and try again.");
    if (error instanceof TypeError) throw new Error("Cannot reach the local API. Check that the FastAPI backend is running.");
    throw error;
  } finally { clearTimeout(timeout); }
}
async function busy(button, task) {
  const original = button.textContent;
  button.disabled = true;
  button.textContent = "Working…";
  try { return await task(); }
  finally { button.disabled = false; button.textContent = original; }
}
function badge(action) {
  const normalized = String(action || "unknown").toLowerCase();
  const safe = ["approve", "step_up", "review", "decline", "open", "escalated", "confirmed_fraud", "false_positive"].includes(normalized) ? normalized : "";
  const node = el("span", `pill ${safe}`, ({ approve: "Approved", step_up: "Step-up", decline: "Declined", review: "Review" })[normalized] || prettify(normalized));
  if (decisionMeanings[normalized]) node.title = decisionMeanings[normalized];
  return node;
}
function table(headers) {
  const node = el("table");
  const head = el("thead");
  const row = el("tr");
  for (const title of headers) { const cell = el("th", "", title); cell.scope = "col"; row.append(cell); }
  head.append(row);
  const body = el("tbody");
  node.append(head, body);
  return { node, body };
}
function renderTransactions(target, rows, recent = false) {
  if (!rows.length) {
    empty(target, state.transactions.length && !recent ? "No matching transactions" : "A clean slate. A clear view.", state.transactions.length && !recent ? "Try another search or decision filter." : "Submit a synthetic transaction or run a scenario to see real engine decisions here.", { label: "Submit a transaction", run: () => $("#transaction-dialog").showModal() });
    return;
  }
  const { node, body } = table(["Transaction / merchant", "Amount", "Channel", "Risk / 1,000", "Decision", ""]);
  for (const item of rows) {
    const tx = transactionOf(item), decision = decisionOf(item), action = actionOf(item);
    const row = el("tr");
    const identity = el("td");
    identity.append(el("span", "table-main mono", display(idOf(tx))), el("span", "table-sub", `${display(tx.merchant_id)} · ${date(tx.timestamp || tx.created_at)}`));
    const amount = el("td", "money", money(tx.amount, tx.currency));
    const channel = el("td", "", display(tx.channel));
    channel.title = paymentChannels[tx.channel] || "";
    const risk = el("td");
    const score = el("div", `score ${["step_up", "review", "decline"].includes(action) ? action : ""}`);
    const track = el("span", "score-track");
    const fill = el("span");
    fill.style.width = `${Math.max(0, Math.min(100, (Number(decision.score) || 0) / 10))}%`;
    track.append(fill);
    score.append(track, document.createTextNode(numeric(decision.score)));
    risk.append(score);
    const status = el("td"); status.append(badge(action));
    const actions = el("td");
    const button = el("button", "table-action", "Inspect ↗");
    button.setAttribute("aria-label", `Inspect transaction ${display(idOf(tx))}`);
    button.addEventListener("click", () => showTransaction(item));
    actions.append(button);
    row.append(identity, amount, channel, risk, status, actions); body.append(row);
  }
  target.replaceChildren(node);
}
function filteredTransactions() {
  const term = $("#transaction-search").value.trim().toLowerCase();
  const action = $("#action-filter").value;
  const rows = state.transactions.filter(item => {
    const tx = transactionOf(item);
    return (action === "all" || actionOf(item) === action) && [idOf(tx), tx.card_token, tx.merchant_id, tx.device_id].some(value => String(value || "").toLowerCase().includes(term));
  });
  $("#transaction-count").textContent = `${number.format(rows.length)} of ${number.format(state.transactions.length)} loaded`;
  renderTransactions($("#transactions-table"), rows);
}
function showTransaction(item) {
  const tx = transactionOf(item), decision = decisionOf(item);
  const content = $("#detail-content");
  const summary = el("div", "detail-summary");
  const amount = el("div"); amount.append(el("strong", "", money(tx.amount, tx.currency)), el("div", "table-sub", `Risk score: ${numeric(decision.score)} / 1,000`));
  summary.append(amount, badge(actionOf(item)));
  const facts = el("dl", "detail-facts");
  const values = { "Transaction ID": idOf(tx), "Recorded at": date(tx.timestamp || tx.created_at), "Card token": tx.card_token, Merchant: tx.merchant_id, Channel: paymentChannels[tx.channel] ? `${tx.channel} — ${paymentChannels[tx.channel]}` : tx.channel, "Merchant category": merchantCategories[tx.mcc] ? `${tx.mcc} — ${merchantCategories[tx.mcc]}` : tx.mcc, "Transaction country": tx.country, "Amount currency": tx.currency, "Device identifier": tx.device_id };
  if (tx.dataset) Object.assign(values, {
    "Dataset record": `${tx.dataset.name}, row ${tx.dataset.row}, step ${tx.dataset.step}`,
    "Original payment type": tx.dataset.type,
    "Dataset label (not used in scoring)": tx.dataset.is_fraud ? "Fraud" : "Not fraud",
    "Demo adaptation": tx.dataset.adaptation
  });
  for (const [key, value] of Object.entries(values)) { const pair = el("div"); pair.append(el("dt", "", key), el("dd", "", display(value))); facts.append(pair); }
  content.replaceChildren(summary, facts, el("p", "help-text", "Country and currency are separate. This demo accepts INR amounts for every country; it performs no currency conversion. Recorded transactions are read-only."), el("h3", "", "Why this decision?"));
  const signals = decision.signals || decision.reasons || [];
  const signalList = Array.isArray(signals) ? signals : Object.entries(signals).map(([key, value]) => `${key}: ${typeof value === "object" ? JSON.stringify(value) : value}`);
  if (signalList.length) {
    const ul = el("ul", "signals");
    for (const signal of signalList) {
      const detail = signal.detail || signal.description || signal.reason || "No detail recorded";
      ul.append(el("li", "", typeof signal === "string" ? signal : `${signal.name || "Signal"}: ${typeof detail === "object" ? JSON.stringify(detail) : detail} (score ${numeric(signal.score)})`));
    }
    content.append(ul);
  } else content.append(el("p", "help-text", decision.explanation || "The API returned no individual risk signals for this transaction."));
  const details = el("details"); details.append(el("summary", "", "Full recorded response"), el("pre", "code-preview", JSON.stringify(item, null, 2))); content.append(details);
  if (!$("#detail-dialog").open) $("#detail-dialog").showModal();
}
function renderMetrics(data) {
  $("#metric-total").textContent = numeric(data.total_transactions);
  $("#metric-amount").textContent = `${money(data.total_amount)} processed`;
  $("#metric-approval").textContent = data.approval_rate == null ? "—" : `${Number(data.approval_rate).toFixed(1)}%`;
  $("#metric-flagged").textContent = numeric(data.flagged_transactions);
  $("#metric-latency").textContent = data.average_latency_ms == null ? "—" : `${Number(data.average_latency_ms).toFixed(1)} ms`;
  $("#metric-rules").textContent = numeric(data.active_rules);
  renderTimeline(data.timeline || []);
  const decisions = data.decisions || {};
  const counts = ["approve", "step_up", "review", "decline"].map(key => Number(decisions[key] ?? 0));
  const total = counts.reduce((a, b) => a + b, 0);
  const chart = $("#decision-chart"), legend = $("#decision-legend");
  const colors = ["#278375", "#829eae", "#d7ab65", "#cd8057"];
  const donut = el("div", "donut");
  const stops = [], labels = ["Approved", "Step-up", "Review", "Declined"];
  let current = 0;
  counts.forEach((count, i) => { const end = current + (total ? count / total * 100 : 0); stops.push(`${colors[i]} ${current}% ${end}%`); current = end; });
  donut.style.background = total ? `conic-gradient(${stops.join(",")})` : "#eef1e8";
  donut.setAttribute("role", "img"); donut.setAttribute("aria-label", total ? counts.map((count, i) => `${labels[i]}: ${count}`).join(", ") : "No decisions recorded");
  const center = el("div", "donut-inner"); center.append(el("strong", "", number.format(total)), el("span", "", "total decisions")); donut.append(center); chart.replaceChildren(donut);
  legend.replaceChildren();
  counts.forEach((count, i) => { const item = el("div", "decision-item"); const dot = el("i", "legend-dot"); dot.style.background = colors[i]; item.append(dot, document.createTextNode(labels[i]), el("strong", "", number.format(count))); legend.append(item); });
}
function renderTimeline(data) {
  const target = $("#timeline");
  const rows = Array.isArray(data) ? data : Object.entries(data).map(([time, count]) => ({ time, count }));
  target.classList.toggle("empty-chart", !rows.length);
  if (!rows.length) { empty(target, "Your activity starts here", "Run a synthetic scenario to see the payment pulse."); $("#timeline-caption").textContent = "No activity yet"; return; }
  const recent = rows.slice(-12);
  const max = Math.max(1, ...recent.map(row => Number(row.count || row.total || row.transactions || 0)));
  target.replaceChildren();
  recent.forEach(row => {
    const count = Number(row.count || row.total || row.transactions || 0);
    const raw = row.time || row.timestamp || row.hour || row.date || row.label || row.bucket;
    const parsed = new Date(raw);
    const label = raw && !Number.isNaN(parsed.getTime()) ? parsed.toLocaleDateString("en-IN", { day: "2-digit", month: "short", timeZone: "UTC" }) : display(raw);
    const bar = el("div", "timeline-bar"); bar.style.height = `${Math.max(2, count / max * 92)}%`;
    bar.setAttribute("role", "img"); bar.setAttribute("aria-label", `${display(raw)}: ${count} transactions`);
    bar.title = `${display(raw)}: ${count} transactions`;
    bar.append(el("span", "timeline-value", numeric(count)), el("span", "timeline-label", label)); target.append(bar);
  });
  $("#timeline-caption").textContent = `${recent.length} recorded days (UTC)`;
}
function renderCases(data) {
  const rows = list(data), target = $("#cases-list");
  $("#case-count").textContent = `${rows.length} cases`;
  if (!rows.length) { empty(target, "Nothing needs a second look.", "Cases created by the detection engine will appear here for analyst review."); return; }
  target.replaceChildren();
  for (const item of rows) {
    const card = el("article", "record-card"), title = el("div", "record-title");
    title.append(el("h3", "mono", display(item.id || item.case_id)), badge(item.status || "open"));
    const meta = el("div", "record-meta");
    meta.append(el("span", "", `Transaction ${display(item.transaction_id || item.transaction?.id)}`), el("span", "", date(item.created_at || item.timestamp)));
    card.append(title, meta, el("p", "", item.reason || item.summary || `Decision: ${display(item.decision?.action || item.action || item.status)}`));
    const details = el("details"); details.append(el("summary", "text-link", "Recorded case details"), el("pre", "code-preview", JSON.stringify(item, null, 2))); card.append(details);
    if (["confirmed_fraud", "false_positive"].includes(item.status)) {
      card.append(el("p", "help-text", `Resolved ${date(item.updated_at)}. ${item.notes || ""}`));
      target.append(card);
      continue;
    }
    const form = el("form", "case-form");
    const choiceLabel = el("label", "", "Resolution"), select = el("select");
    for (const [value, label] of [["confirmed_fraud", "Confirm fraud"], ["false_positive", "False positive"], ["escalate", "Escalate"]]) { const option = el("option", "", label); option.value = value; select.append(option); }
    choiceLabel.append(select);
    const noteLabel = el("label", "", "Analyst notes"), notes = el("input"); notes.placeholder = "Reason for your decision"; notes.maxLength = 4000; notes.required = true; noteLabel.append(notes);
    const submit = el("button", "button secondary", "Record decision"); submit.type = "submit";
    form.append(choiceLabel, noteLabel, submit);
    form.addEventListener("submit", async event => {
      event.preventDefault();
      if (!notes.value.trim()) { toast("Enter a reason for the case decision.", true); notes.focus(); return; }
      await busy(submit, async () => {
        try { await api(`/cases/${encodeURIComponent(item.id || item.case_id)}/decision`, { method: "PUT", body: { decision: select.value, notes: notes.value.trim() } }); toast("Case decision recorded in the local audit trail."); await loadView(); }
        catch (error) { toast(error.message, true); }
      });
    });
    card.append(form); target.append(card);
  }
}
function renderRules(data) {
  const rows = list(data), target = $("#rules-list"); $("#rule-count").textContent = `${rows.length} rules`;
  if (!rows.length) { empty(target, "Your policy starts here.", "Create a rule to tailor the detection engine to your synthetic tests."); return; }
  target.replaceChildren();
  for (const item of rows) {
    const card = el("article", "record-card"), title = el("div", "record-title");
    title.append(el("h3", "", item.name || item.id || "Detection rule"), el("span", "quiet-tag", `v${item.version} · ${item.enabled === false ? "Disabled" : "Enabled"}`));
    card.append(title);
    if (item.description) card.append(el("p", "", item.description));
    card.append(el("pre", "code-preview", JSON.stringify(item, null, 2)));
    const edit = el("button", "button secondary", "Edit rule");
    edit.addEventListener("click", () => {
      state.editingRule = { id: item.id, version: item.version };
      const { name, category, enabled, weight, block, conditions } = item;
      $("#rule-json").value = JSON.stringify({ name, category, enabled, weight, block, conditions }, null, 2);
      $("#rule-editor-title").textContent = `Edit rule · v${item.version}`;
      $("#rule-submit").textContent = "Save new version";
      $("#rule-cancel").hidden = false;
      $("#rule-json").focus();
    });
    const versions = el("button", "button secondary", "Version history");
    const history = el("div"); history.setAttribute("aria-live", "polite");
    versions.addEventListener("click", () => busy(versions, async () => {
      try {
        const data = await api(`/rules/${encodeURIComponent(item.id)}/versions`);
        history.replaceChildren(el("pre", "code-preview", JSON.stringify(list(data), null, 2)));
      } catch (error) { toast(error.message, true); }
    }));
    const actions = el("div", "rule-actions"); actions.append(edit, versions);
    card.append(actions, history); target.append(card);
  }
}
function renderAudit(data) {
  const rows = list(data), target = $("#audit-table"); $("#audit-count").textContent = `${rows.length} events`;
  if (!rows.length) { empty(target, "The record begins with an action.", "Transaction decisions and analyst activity will appear in the local audit trail."); return; }
  const { node, body } = table(["Event", "Recorded at", "Reference", "Evidence"]);
  for (const item of rows) {
    const row = el("tr"), details = el("details");
    details.append(el("summary", "text-link", "Inspect event"), el("pre", "code-preview", JSON.stringify(item, null, 2)));
    const evidence = el("td"); evidence.append(details);
    row.append(el("td", "table-main", prettify(item.event_type || item.event || item.type || item.action)), el("td", "", date(item.timestamp || item.created_at)), el("td", "mono", display(item.entity_id || item.transaction_id || item.id || item.sequence)), evidence); body.append(row);
  }
  target.replaceChildren(node);
}
function renderNetwork(data) {
  const nodes = data.nodes || [], edges = data.edges || data.links || [];
  const target = $("#network-graph"), entities = $("#network-entities"), detail = $("#network-detail");
  $("#network-count").textContent = `${nodes.length} entities · ${edges.length} links`;
  entities.replaceChildren(); detail.textContent = "Select an entity to inspect its recorded data.";
  $("#network-controls")?.remove();
  if (!nodes.length) { empty(target, "No connections recorded yet.", "A fraud-ring simulation can reveal relationships between synthetic payment entities."); return; }
  const shown = nodes.slice(0, 80), positions = new Map(), svgNS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(svgNS, "svg"); svg.setAttribute("viewBox", "0 0 900 380"); svg.setAttribute("role", "group"); svg.setAttribute("aria-label", "Recorded entity relationships");
  const choose = item => { detail.replaceChildren(el("strong", "", display(item.label || item.id)), el("pre", "code-preview", JSON.stringify(item, null, 2))); };
  shown.forEach((item, i) => {
    const angle = i * Math.PI * (3 - Math.sqrt(5));
    const radius = shown.length === 1 ? 0 : Math.sqrt((i + 1) / shown.length);
    positions.set(String(item.id), { x: 450 + Math.cos(angle) * radius * 365, y: 190 + Math.sin(angle) * radius * 140 });
  });
  for (const edge of edges) {
    const source = positions.get(String(typeof edge.source === "object" ? edge.source.id : edge.source || edge.from));
    const destination = positions.get(String(typeof edge.target === "object" ? edge.target.id : edge.target || edge.to));
    if (!source || !destination) continue;
    const line = document.createElementNS(svgNS, "line"); line.setAttribute("class", "network-edge");
    for (const [key, value] of Object.entries({ x1: source.x, y1: source.y, x2: destination.x, y2: destination.y })) line.setAttribute(key, value);
    const title = document.createElementNS(svgNS, "title"); title.textContent = `${numeric(edge.transaction_count)} recorded transactions`; line.append(title); svg.append(line);
  }
  for (const item of shown) {
    const position = positions.get(String(item.id)), group = document.createElementNS(svgNS, "g");
    group.setAttribute("class", "network-node"); group.setAttribute("tabindex", "0"); group.setAttribute("role", "button"); group.setAttribute("aria-label", `Inspect ${display(item.label || item.id)}`);
    const circle = document.createElementNS(svgNS, "circle"); circle.setAttribute("cx", position.x); circle.setAttribute("cy", position.y); circle.setAttribute("r", item.type === "card" ? 11 : 8);
    circle.setAttribute("fill", ({ card: "#1e8175", device: "#d28e5b", merchant: "#98af75", transaction: "#8198a0" })[item.type] || "#738e79");
    const label = document.createElementNS(svgNS, "text"); label.setAttribute("x", position.x); label.setAttribute("y", position.y + 24); label.setAttribute("text-anchor", "middle"); label.textContent = String(item.label || item.id).slice(0, 20);
    group.append(circle, label); group.addEventListener("click", () => choose(item)); group.addEventListener("keydown", event => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); choose(item); } }); svg.append(group);
  }
  target.replaceChildren(svg);
  const controls = el("div", "network-controls");
  controls.id = "network-controls";
  controls.setAttribute("role", "group");
  controls.setAttribute("aria-label", "Graph zoom controls");
  const zoomOut = el("button", "button secondary", "−");
  const zoomIn = el("button", "button secondary", "+");
  const reset = el("button", "button secondary", "Reset view");
  zoomOut.setAttribute("aria-label", "Zoom out");
  zoomIn.setAttribute("aria-label", "Zoom in");
  const level = el("span", "quiet-tag", "100%");
  level.setAttribute("aria-live", "polite");
  controls.append(zoomOut, level, zoomIn, reset, el("span", "help-text", "Teal: card · Orange: device. Scroll to explore when zoomed in."));
  target.before(controls);
  let zoom = 1;
  function setZoom(value) {
    const oldWidth = svg.getBoundingClientRect().width;
    const oldHeight = svg.getBoundingClientRect().height;
    const centerX = (target.scrollLeft + target.clientWidth / 2) / oldWidth;
    const centerY = (target.scrollTop + target.clientHeight / 2) / oldHeight;
    zoom = Math.max(0.5, Math.min(3, value));
    svg.style.width = `${zoom * 100}%`;
    svg.style.height = `${target.clientHeight * zoom}px`;
    level.textContent = `${Math.round(zoom * 100)}%`;
    zoomOut.disabled = zoom <= 0.5;
    zoomIn.disabled = zoom >= 3;
    target.scrollLeft = centerX * svg.getBoundingClientRect().width - target.clientWidth / 2;
    target.scrollTop = centerY * svg.getBoundingClientRect().height - target.clientHeight / 2;
  }
  zoomOut.addEventListener("click", () => setZoom(zoom - 0.25));
  zoomIn.addEventListener("click", () => setZoom(zoom + 0.25));
  reset.addEventListener("click", () => { setZoom(1); target.scrollTo(0, 0); });
  if (nodes.length > 80) detail.textContent = "Graph shows the first 80 entities for readability. All returned entities are selectable below.";
  for (const item of nodes) { const button = el("button", "entity-chip", `${prettify(item.type)} · ${display(item.label || item.id)}`); button.addEventListener("click", () => choose(item)); entities.append(button); }
}
function renderReceipts(data) {
  const rows = list(data), target = $("#receipts-table");
  $("#receipts-count").textContent = `${data.counts?.pending || 0} pending`;
  if (!rows.length) { empty(target, "No receipts yet", "Submit a payment or run a simulation."); return; }
  const table = el("table"), head = el("thead"), header = el("tr"), body = el("tbody");
  ["Transaction ID", "Status", "Attempts", "Received", "Decision"].forEach(text => header.append(el("th", "", text)));
  head.append(header);
  for (const row of rows) {
    const tr = el("tr");
    [row.transaction_id, prettify(row.status), row.attempts, date(row.created_at)].forEach(text => tr.append(el("td", "", text)));
    const cell = el("td");
    if (row.status === "completed" && row.result?.decision) {
      const button = el("button", "table-action", prettify(row.result.decision.action) + " ↗");
      button.addEventListener("click", () => showTransaction(row.result));
      cell.append(button);
    } else cell.textContent = row.status === "pending" ? "Awaiting scoring" : "Request rejected";
    tr.append(cell); body.append(tr);
  }
  table.append(head, body); target.replaceChildren(table);
}
fetch("/healthz").then(response => response.json()).then(health => {
  if (health.service === "ingestion") $("#receipts-navigation").style.display = "";
}).catch(() => {});

async function loadView() {
  const version = ++state.request, view = state.view;
  $("#error-banner").hidden = true;
  $("#refresh").setAttribute("aria-busy", "true");
  const targets = { overview: ["#recent-transactions", "#timeline", "#decision-chart"], transactions: ["#transactions-table"], receipts: ["#receipts-table"], cases: ["#cases-list"], rules: ["#rules-list"], audit: ["#audit-table"], network: ["#network-graph"] };
  targets[view].forEach(selector => loading($(selector)));
  try {
    if (view === "overview") {
      const results = await Promise.allSettled([api("/dashboard/metrics"), api("/transactions")]);
      if (version !== state.request) return;
      if (results[0].status === "fulfilled") renderMetrics(results[0].value);
      else { $("#timeline").classList.add("empty-chart"); empty($("#timeline"), "Metrics unavailable", "Refresh when the local API is ready."); empty($("#decision-chart"), "No data available", "Unable to load decisions."); $("#decision-legend").replaceChildren(); ["total", "approval", "flagged", "latency"].forEach(key => { $(`#metric-${key}`).textContent = "—"; }); $("#metric-amount").textContent = "Unable to load metrics"; }
      if (results[1].status === "fulfilled") { state.transactions = list(results[1].value); renderTransactions($("#recent-transactions"), state.transactions.slice(0, 5), true); }
      else empty($("#recent-transactions"), "Transactions unavailable", "The local API could not return transactions.");
      const failure = results.find(result => result.status === "rejected"); if (failure) throw failure.reason;
    } else {
      const endpoint = ({ transactions: "/transactions", receipts: "/receipts", cases: "/cases", rules: "/rules", audit: "/audit", network: "/graph" })[view];
      const data = await api(endpoint);
      if (version !== state.request) return;
      if (view === "transactions") { state.transactions = list(data); filteredTransactions(); }
      else ({ receipts: renderReceipts, cases: renderCases, rules: renderRules, audit: renderAudit, network: renderNetwork })[view](data);
    }
    $("#last-updated").textContent = `Synced ${new Date().toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" })}`;
  } catch (error) {
    if (version !== state.request) return;
    if (view !== "overview") targets[view].forEach(selector => empty($(selector), "Unable to load this view", "Check the local API connection, then refresh.", { label: "Try again", run: loadView }));
    showError(error);
  } finally { if (version === state.request) $("#refresh").setAttribute("aria-busy", "false"); }
}
function navigate() {
  const requested = location.hash.slice(1), view = Object.hasOwn(views, requested) ? requested : "overview";
  state.view = view;
  for (const item of document.querySelectorAll(".view")) item.hidden = item.id !== `view-${view}`;
  for (const link of document.querySelectorAll("nav a")) { const selected = link.dataset.view === view; link.classList.toggle("active", selected); if (selected) link.setAttribute("aria-current", "page"); else link.removeAttribute("aria-current"); }
  $("#breadcrumb-name").textContent = views[view][0]; $("#page-title").textContent = views[view][1]; $("#page-description").textContent = views[view][2];
  document.title = `${views[view][0]} | ShieldPay`;
  loadView();
}

function resetRuleEditor() {
  state.editingRule = null;
  $("#rule-json").value = JSON.stringify({ name: "High-value signal", category: "amount", enabled: true, weight: 400, block: false, conditions: { field: "amount", op: "gt", value: 50000 } }, null, 2);
  $("#rule-editor-title").textContent = "Rule editor";
  $("#rule-submit").textContent = "Create rule";
  $("#rule-cancel").hidden = true;
}
function setupHelp() {
  const dialog = el("dialog");
  dialog.id = "glossary-dialog";
  dialog.setAttribute("aria-labelledby", "glossary-title");
  const header = el("div", "dialog-header");
  const title = el("h2", "", "Payment & risk glossary");
  title.id = "glossary-title";
  const close = el("button", "icon-button", "×");
  close.setAttribute("aria-label", "Close glossary");
  close.addEventListener("click", () => dialog.close());
  header.append(title, close);
  const content = el("div", "detail-content");
  const sections = [
    ["Payment channels", paymentChannels],
    ["Merchant categories used in this demo", merchantCategories],
    ["Engine decisions and case statuses", decisionMeanings],
    ["Identifiers and measurements", {
      "Card token": "A synthetic stable substitute for a payment credential, such as tok_demo_card_001. Reusing it links a card's history. This app does not tokenize real cards; UPI uses the same simplified identifier even though UPI does not require a card.",
      "Device ID": "An identifier for a particular device or payment context, not a type such as Android. The app accepts the supplied ID; it does not fingerprint your browser.",
      "Merchant ID vs MCC": "Merchant ID identifies one seller. MCC classifies its business. Other four-digit MCCs are accepted; this list is not a complete MCC directory.",
      "Country vs currency": "Country is the supplied transaction geography (IN = India, US = United States). Currency is the unit of the amount. This demo accepts only INR and does not convert USD to INR. Country is editable when creating a payment; saved payments cannot be edited.",
      "Decision latency": "Time after validation through preparation, database lock/history reads and scoring. Excludes transaction/case/audit inserts, commit, HTTP/network and rendering time. Dashboard shows the mean of saved payment timings.",
      "Risk score": "Rule weights + statistical contribution (up to 180) + device relationship contribution (up to 220), capped at 1,000. These are demo policy points, not a probability of fraud.",
      "Idempotency": "Retrying the same supplied transaction ID and payload returns the existing decision without creating another payment. Reusing that ID with different data is rejected.",
      "Audit integrity": "Checks event hashes, sequence, links and stored chain head. It does not prove a decision is correct or protect against an administrator rewriting the entire chain."
    }]
  ];
  for (const [heading, entries] of sections) {
    content.append(el("h3", "", heading));
    const definitions = el("dl", "glossary-definitions");
    for (const [term, definition] of Object.entries(entries)) definitions.append(el("dt", "", term), el("dd", "", definition));
    content.append(definitions);
  }
  dialog.append(header, content);
  document.body.append(dialog);
  const open = el("button", "button secondary glossary-open", "Glossary");
  open.id = "glossary-open";
  open.addEventListener("click", () => dialog.showModal());
  $(".topbar-right").prepend(open);
  const form = $("#transaction-form");
  const hints = {
    card_token: "Stable synthetic card identifier; reuse it to test spending history.",
    device_id: "Specific device identifier, not a device type. Reuse it to test shared-device links.",
    currency: "INR only; no exchange-rate conversion is performed.",
    country: "Editable two-letter transaction country, e.g. IN or US. Independent of currency.",
    mcc: "5411: groceries · 7995: gambling · 6051: quasi-cash · 6011: ATM cash."
  };
  for (const [name, text] of Object.entries(hints)) {
    const field = $(`[name="${name}"]`, form);
    const hint = el("small", "field-help", text);
    hint.id = `help-${name}`;
    field.setAttribute("aria-describedby", hint.id);
    field.after(hint);
  }
  for (const option of $('[name="channel"]', form).options) {
    option.value = option.textContent;
    option.textContent = `${option.value} — ${paymentChannels[option.value]}`;
  }
  $("#metric-latency").nextElementSibling.title = "After validation through scoring, including database lock/history reads; excludes inserts, commit, HTTP/network time and browser rendering.";
}
setupHelp();
resetRuleEditor();
$("#rule-cancel").addEventListener("click", resetRuleEditor);
$("#new-transaction").addEventListener("click", () => $("#transaction-dialog").showModal());
$("#connection-open").addEventListener("click", () => $("#connection-dialog").showModal());
// Keep connection settings accessible when the desktop sidebar is hidden.
const mobileConnection = el("button", "icon-button", "⚙"); mobileConnection.setAttribute("aria-label", "API connection settings"); mobileConnection.title = "API connection settings"; mobileConnection.addEventListener("click", () => $("#connection-dialog").showModal()); $(".topbar-right").insertBefore(mobileConnection, $("#refresh"));
document.querySelectorAll("[data-close]").forEach(button => button.addEventListener("click", () => button.closest("dialog").close()));
$("#refresh").addEventListener("click", loadView);
$("#connection-form").addEventListener("submit", event => { event.preventDefault(); state.key = $("#api-key").value.trim(); $("#connection-dialog").close(); loadView(); });
$("#clear-key").addEventListener("click", () => { state.key = ""; $("#api-key").value = ""; toast("Returned to the public PaySim demo."); loadView(); });
$("#transaction-filter").addEventListener("submit", event => event.preventDefault());
$("#transaction-search").addEventListener("input", filteredTransactions);
$("#action-filter").addEventListener("change", filteredTransactions);
$("#transaction-form").addEventListener("submit", async event => {
  event.preventDefault(); const form = event.currentTarget, button = $("button[type=submit]", form); $("#transaction-form-error").hidden = true;
  const body = Object.fromEntries(new FormData(form)); body.amount = Number(body.amount); body.country = body.country.toUpperCase();
  await busy(button, async () => {
    try { const result = await api("/transactions", { method: "POST", body }); $("#transaction-dialog").close(); if (result.status === "pending") { toast(`Payment received; scoring pending. Receipt: ${result.transaction_id}. It will retry automatically.`); } else { showTransaction(result); toast("Synthetic transaction evaluated."); } await loadView(); }
    catch (error) { $("#transaction-form-error").textContent = error.message; $("#transaction-form-error").hidden = false; }
  });
});
$("#simulation-form").addEventListener("submit", async event => {
  event.preventDefault(); const button = $("button", event.currentTarget), scenario = $("#scenario").value;
  const connectionKey = state.key;
  await busy(button, async () => {
    try {
      if (scenario === "dataset") {
        for (let index = 0; index < 25; index++) {
          if (state.key !== connectionKey) throw new Error("Connection changed; replay stopped. Completed records remain saved.");
          await api("/simulate", { method: "POST", body: { scenario, count: 1 } });
          button.textContent = `Replaying PaySim ${index + 1}/25…`;
          $("#simulation-progress").textContent = `Scored ${index + 1} of 25 PaySim records.`;
          await loadView();
        }
        toast("25 PaySim dataset records replayed and scored.");
      } else {
        const result = await api("/simulate", { method: "POST", body: { scenario } });
        toast(`${prettify(scenario)}: ${result.items?.length ?? result.count ?? 0} synthetic transactions submitted.`);
        await loadView();
      }
    }
    catch (error) { toast(error.message, true); }
  });
});
$("#rule-form").addEventListener("submit", async event => {
  event.preventDefault(); const button = $("button[type=submit]", event.currentTarget); let body;
  try { body = JSON.parse($("#rule-json").value); if (!body || Array.isArray(body) || typeof body !== "object") throw new Error("Use a JSON object for the rule."); }
  catch (error) { toast(`Invalid rule JSON: ${error.message}`, true); return; }
  const editing = state.editingRule;
  if (editing) body.expected_version = editing.version;
  let saved = false;
  $("#rule-cancel").disabled = true;
  await busy(button, async () => {
    try {
      const result = await api(editing ? `/rules/${encodeURIComponent(editing.id)}` : "/rules", { method: editing ? "PUT" : "POST", body });
      saved = true;
      toast(`Detection rule ${editing ? "updated" : "created"}. Version ${result.version} recorded.`);
      await loadView();
    } catch (error) { toast(error.message, true); }
  });
  $("#rule-cancel").disabled = false;
  if (saved) resetRuleEditor();
});
$("#verify-audit").addEventListener("click", async event => {
  const target = $("#audit-verification"); target.hidden = true;
  await busy(event.currentTarget, async () => {
    try { const result = await api("/audit/verify"); const valid = result.valid; target.className = valid === true ? "banner" : "banner error"; target.textContent = valid === true ? `Audit integrity verified. ${numeric(result.checked)} events checked.` : valid === false ? `Audit verification failed. ${result.error || "The local chain contains an integrity mismatch."}` : `Verification response: ${JSON.stringify(result)}`; target.hidden = false; }
    catch (error) { target.className = "banner error"; target.textContent = error.message; target.hidden = false; }
  });
});
window.addEventListener("hashchange", navigate);
navigate();
