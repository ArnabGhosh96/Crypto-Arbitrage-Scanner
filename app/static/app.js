const state = { paused: false, latest: null, refreshTimer: null, sortOrder: "desc", selectedAssets: new Set(["BTC", "ETH", "XAUT"]) };
const $ = (selector) => document.querySelector(selector);
const money = (value, digits = 2) => Number(value ?? 0).toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits });
const dateTime = (milliseconds) => milliseconds ? new Date(milliseconds).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "—";
const escapeHtml = (value) => String(value ?? "").replace(/[&<>'"]/g, (char) => ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", "'":"&#039;", '"':"&quot;" }[char]));

function filterParams(refresh = false) {
  const params = new URLSearchParams({
    assets: [...state.selectedAssets].join(","),
    option_type: $("#optionType").value,
    sort: $("#sort").value,
    sort_order: state.sortOrder,
    min_diff: $("#minDiff").value || "0",
    min_percent: $("#minPercent").value || "0",
    min_price: $("#minPrice").value || "0",
    limit: "100",
  });
  if ($("#expiry").value) params.set("expiry", $("#expiry").value);
  if (refresh) params.set("refresh", "true");
  return params;
}

async function load(refresh = false) {
  if (state.paused) return;
  $("#updated").textContent = "Updating market snapshot…";
  try {
    const response = await fetch(`/api/scanner?${filterParams(refresh)}`, { headers: { Accept: "application/json" } });
    if (!response.ok) throw new Error(`Scanner request returned ${response.status}`);
    state.latest = await response.json();
    render(state.latest);
  } catch (error) {
    $("#updated").textContent = `Update failed · ${error.message}`;
    $("#feedStatus").textContent = "Feed unavailable";
    $("#rows").innerHTML = `<tr><td colspan="10" class="empty">Unable to load public data. ${escapeHtml(error.message)}</td></tr>`;
  }
}

function render(data) {
  $("#updated").textContent = `Updated ${dateTime(data.updated_at_ms)}`;
  $("#matchedCount").textContent = money(data.stats.matched_contracts, 0);
  $("#edgeCount").textContent = money(data.stats.executable_edges, 0);
  $("#shownCount").textContent = money(data.stats.rows_shown, 0);
  $("#bestEdge").textContent = `$${money(data.stats.best_net_edge)}`;
  $("#feeLabel").textContent = `Fee assumptions: Delta ${data.fees.delta_taker_bps} bps · Bybit ${data.fees.bybit_taker_bps} bps`;
  const healthy = data.providers.filter((provider) => provider.status === "ok").length;
  $("#feedStatus").textContent = `${healthy}/${data.providers.length} feeds healthy`;
  $("#tableSubhead").textContent = data.time_note;
  renderExpiries(data.available_expiries);
  renderProviders(data.providers);
  renderRows(data.opportunities);
  updateSortIndicator();
}

function renderExpiries(expiries) {
  const element = $("#expiry");
  const before = element.value;
  element.innerHTML = '<option value="">All matching dates</option>' + expiries.map((expiry) => `<option value="${escapeHtml(expiry)}">${escapeHtml(expiry)}</option>`).join("");
  if (expiries.includes(before)) element.value = before;
}

function renderProviders(providers) {
  $("#providers").innerHTML = providers.map((provider) => {
    const error = provider.error ? ` · ${escapeHtml(provider.error)}` : "";
    return `<div class="provider"><i class="provider-status ${provider.status === "ok" ? "" : "degraded"}"></i><strong>${provider.exchange === "delta" ? "Delta India" : "Bybit"}</strong><span class="provider-copy">${provider.instruments} options · ${provider.quotes} quotes${error}</span></div>`;
  }).join("");
}

function renderRows(rows) {
  const target = $("#rows");
  if (!rows.length) {
    target.innerHTML = '<tr><td colspan="10" class="empty">No positive buy-on-Delta, sell-on-Bybit edges for the selected filters. Matching still requires an identical asset, expiry date, strike, and call/put side.</td></tr>';
    return;
  }
  target.innerHTML = rows.map((row) => {
    const sideClass = row.side === "call" ? "call" : "put";
    const deltaTime = dateTime(row.delta_expiry_ms);
    const bybitTime = dateTime(row.bybit_expiry_ms);
    return `<tr class="data-row">
      <td><strong>${escapeHtml(row.asset)}</strong><span class="sub">${escapeHtml(row.expiry_date)}</span></td>
      <td><strong>$${money(row.strike, 0)}</strong><span class="type ${sideClass}">${row.side === "call" ? "C" : "P"}</span></td>
      <td>${pricePair(row.delta_bid, row.delta_ask)}</td><td>${price(row.delta_mark)}</td>
      <td>${pricePair(row.bybit_bid, row.bybit_ask)}</td><td>${price(row.bybit_mark)}</td>
      <td><span class="route-tag">${row.buy_exchange === "delta" ? "Delta" : "Bybit"} → ${row.sell_exchange === "delta" ? "Delta" : "Bybit"}</span></td>
      <td class="positive">+$${money(row.gross_edge)}</td><td class="positive">+${money(row.edge_percent)}%</td><td class="positive">+$${money(row.net_edge)}</td>
    </tr>
    <tr class="detail-row"><td colspan="10">Delta: ${escapeHtml(row.delta_symbol)} · ${deltaTime} · contract size ${row.delta_contract_size ?? "—"}<span class="separator">|</span>Bybit: ${escapeHtml(row.bybit_symbol)} · ${bybitTime} · contract size ${row.bybit_contract_size ?? "—"}<span class="separator">|</span>Premiums are exchange-reported; check liquidity, settlement terms, and your fees before trading.</td></tr>`;
  }).join("");
}

function price(value) { return value == null ? '<span class="muted">—</span>' : `$${money(value)}`; }
function pricePair(bid, ask) { return bid == null && ask == null ? '<span class="muted">—</span>' : `$${money(bid)} <span class="muted">/</span> $${money(ask)}`; }

function updateSortIndicator() {
  const isPercent = $("#sort").value === "edge_percent";
  $("#percentSort").classList.toggle("is-active", isPercent);
  $("#percentSortIcon").textContent = isPercent ? (state.sortOrder === "desc" ? "↓" : "↑") : "↕";
}

function schedule() {
  window.clearInterval(state.refreshTimer);
  state.refreshTimer = window.setInterval(() => load(false), 10_000);
}

document.querySelectorAll(".segment").forEach((button) => button.addEventListener("click", () => {
  const asset = button.dataset.asset;
  if (state.selectedAssets.has(asset) && state.selectedAssets.size === 1) return;
  state.selectedAssets.has(asset) ? state.selectedAssets.delete(asset) : state.selectedAssets.add(asset);
  button.classList.toggle("is-active", state.selectedAssets.has(asset));
  load(false);
}));

[$("#expiry"), $("#optionType"), $("#sort"), $("#minDiff"), $("#minPercent"), $("#minPrice")].forEach((element) => {
  element.addEventListener("change", () => {
    if (element.id === "sort") state.sortOrder = "desc";
    updateSortIndicator();
    load(false);
  });
});
$("#percentSort").addEventListener("click", () => {
  const sort = $("#sort");
  if (sort.value === "edge_percent") {
    state.sortOrder = state.sortOrder === "desc" ? "asc" : "desc";
  } else {
    sort.value = "edge_percent";
    state.sortOrder = "desc";
  }
  updateSortIndicator();
  load(false);
});
$("#refreshButton").addEventListener("click", () => load(true));
$("#pauseButton").addEventListener("click", (event) => {
  state.paused = !state.paused;
  event.currentTarget.textContent = state.paused ? "Resume" : "Pause";
  event.currentTarget.classList.toggle("is-paused", state.paused);
  $("#updated").textContent = state.paused ? "Scanner paused" : "Resuming…";
  if (!state.paused) load(false);
});

updateSortIndicator();
load(false);
schedule();

const CALCULATOR_KEY = "quantityCalculator";
const calculator = {
  venue: "coindcx",
  quantity: "1",
  delta: { rate: "85", lots: "1000" },
  coindcx: { rate: "106", lots: "100" },
  shark: { rate: "106", lots: "100" },
  coinswitch: { rate: "106", lots: "100" },
};
const decimal = (value, maximumFractionDigits = 2) => value.toLocaleString(undefined, { maximumFractionDigits });
const lotCount = (value) => `${decimal(value)} ${value === 1 ? "lot" : "lots"}`;

function fillCalculator() {
  const sell = calculator[calculator.venue];
  $("#calcVenue").value = calculator.venue;
  $("#calcQuantity").value = calculator.quantity;
  $("#calcSellRate").value = sell.rate;
  $("#calcSellLots").value = sell.lots;
  $("#calcDeltaRate").value = calculator.delta.rate;
  $("#calcDeltaLots").value = calculator.delta.lots;
}

function readCalculator() {
  calculator.quantity = $("#calcQuantity").value;
  calculator[calculator.venue] = { rate: $("#calcSellRate").value, lots: $("#calcSellLots").value };
  calculator.delta = { rate: $("#calcDeltaRate").value, lots: $("#calcDeltaLots").value };
}

function renderCalculator() {
  const venueName = $("#calcVenue").selectedOptions[0].text;
  document.querySelectorAll(".calc-venue-name").forEach((element) => { element.textContent = venueName; });
  const sell = calculator[calculator.venue];
  const inputs = [calculator.quantity, sell.rate, sell.lots, calculator.delta.rate, calculator.delta.lots].map(Number);
  const [quantity, sellRate, sellLotsPerBtc, deltaRate, deltaLotsPerBtc] = inputs;
  const note = $("#calcNote");
  if (!inputs.every((value) => value > 0)) {
    ["#calcSellResult", "#calcBuyResult"].forEach((selector) => { $(selector).textContent = "—"; });
    ["#calcSellBtc", "#calcBuyBtc"].forEach((selector) => { $(selector).textContent = ""; });
    note.textContent = "Enter a value above 0 in every field.";
    note.classList.add("is-warning");
    return;
  }

  // A $1 move is worth quantity × ₹/$ on each side, so Delta's lower rate needs a larger quantity to match.
  const sellLots = quantity * sellLotsPerBtc;
  const exactBuyLots = quantity * (sellRate / deltaRate) * deltaLotsPerBtc;
  const buyLots = Math.round(exactBuyLots);
  const buyQuantity = buyLots / deltaLotsPerBtc;
  $("#calcSellResult").textContent = lotCount(sellLots);
  $("#calcSellBtc").textContent = `${decimal(quantity, 8)} BTC`;
  $("#calcBuyResult").textContent = lotCount(buyLots);
  $("#calcBuyBtc").textContent = `${decimal(buyQuantity, 8)} BTC`;

  const isWholeLots = Math.abs(sellLots - Math.round(sellLots)) < 1e-6;
  note.classList.toggle("is-warning", !isWholeLots);
  note.textContent = isWholeLots
    ? `${decimal(quantity, 8)} BTC × ${decimal(sellRate, 4)} ÷ ${decimal(deltaRate, 4)} × ${decimal(deltaLotsPerBtc)} = ${decimal(exactBuyLots)} lots, rounded to ${decimal(buyLots)}. Each $1 move in the premium is then worth ₹${money(quantity * sellRate)} on ${venueName} and ₹${money(buyQuantity * deltaRate)} on Delta.`
    : `${decimal(quantity, 8)} BTC is not a whole number of lots on ${venueName}. Use multiples of ${decimal(1 / sellLotsPerBtc, 8)} BTC.`;
}

$("#calculator").addEventListener("input", (event) => {
  if (event.target.id === "calcVenue") {
    calculator.venue = event.target.value;
    fillCalculator();
  } else {
    readCalculator();
  }
  renderCalculator();
  try { localStorage.setItem(CALCULATOR_KEY, JSON.stringify(calculator)); } catch { /* Storage is blocked; the calculator still works. */ }
});

try { Object.assign(calculator, JSON.parse(localStorage.getItem(CALCULATOR_KEY))); } catch { /* Keep the defaults. */ }
fillCalculator();
renderCalculator();
