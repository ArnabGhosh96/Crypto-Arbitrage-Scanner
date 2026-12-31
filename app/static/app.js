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
