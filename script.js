const DATA_URL = "data/trading_data.json";
let state = {};
let requestInFlight = false;

const money = n => "₹" + Number(n || 0).toLocaleString("en-IN", {
  minimumFractionDigits: 2, maximumFractionDigits: 2
});
const num = (n, d = 2) => Number(n || 0).toLocaleString("en-IN", {
  maximumFractionDigits: d
});
const get = (obj, paths, fallback = undefined) => {
  for (const path of paths) {
    const value = path.split(".").reduce((v, k) => v == null ? undefined : v[k], obj);
    if (value !== undefined && value !== null && value !== "") return value;
  }
  return fallback;
};
function set(id, value) {
  const el = document.getElementById(id);
  if (el) el.textContent = value;
}
function setBadge(id, text, kind = "neutral") {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = text;
  el.className = "state-badge " + kind;
}
function colorize(elOrId, value) {
  const el = typeof elOrId === "string" ? document.getElementById(elOrId) : elOrId;
  if (!el) return;
  el.classList.remove("positive", "negative");
  if (Number(value) > 0) el.classList.add("positive");
  if (Number(value) < 0) el.classList.add("negative");
}
function formatTime(value) {
  if (!value) return "—";
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? String(value) : d.toLocaleString("en-IN");
}
function cell(value, className = "") {
  const td = document.createElement("td");
  td.textContent = value == null || value === "" ? "—" : String(value);
  if (className) td.className = className;
  return td;
}
function emptyRow(body, colspan, message) {
  body.innerHTML = "";
  const tr = document.createElement("tr");
  const td = cell(message, "empty");
  td.colSpan = colspan;
  tr.appendChild(td);
  body.appendChild(tr);
}
function renderPositions() {
  const body = document.getElementById("positions");
  if (!body) return;
  const positions = state.positions || {};
  const entries = Array.isArray(positions) ? positions : Object.values(positions);
  set("openCount", `${entries.length} / 3`);
  set("heroOpenCount", `${entries.length} / 3`);
  set("positionSide", entries.length ? `${entries.length} ACTIVE` : "NONE");
  if (!entries.length) return emptyRow(body, 10, "No open positions.");

  body.innerHTML = "";
  entries.forEach(p => {
    const qty = Number(p.qty || 0);
    const entry = Number(p.entry_price_inr || 0);
    const current = Number(p.current_price_inr || 0);
    const market = qty * current;
    const pnl = Number(p.unrealized_pnl_inr ?? ((current - entry) * qty - Number(p.entry_fee_inr || 0)));
    const target = get(p, ["partial_target_price_inr", "target_price_inr", "take_profit_price_inr"]);
    const activeSL = get(p, ["active_stop_loss_price_inr", "stop_loss_price_inr", "current_stop_loss_price_inr"]);
    const trailingSL = get(p, ["trailing_stop_price_inr", "trailing_sl_price_inr"]);
    const tr = document.createElement("tr");
    tr.append(
      cell(p.symbol || "—", "asset-cell"),
      cell(num(qty, 8), "mono"),
      cell(money(entry), "mono"),
      cell(money(current), "mono"),
      cell(money(market), "mono"),
      cell(money(pnl), `mono ${pnl >= 0 ? "positive" : "negative"}`),
      cell(target == null ? "Not provided" : money(target), "mono"),
      cell(activeSL == null ? "Not provided" : money(activeSL), "mono"),
      cell(trailingSL == null ? "Not active" : money(trailingSL), "mono"),
      cell(num(p.score), "mono")
    );
    body.appendChild(tr);
  });
}
function renderMomentum() {
  const body = document.getElementById("momentum");
  if (!body) return;
  const coins = (state.top_momentum_coins || []).slice(0, 10);
  if (!coins.length) return emptyRow(body, 9, "No scanner data available.");
  body.innerHTML = "";
  coins.forEach((coin, index) => {
    const signal = coin.bullish ? "BUY SETUP" : coin.bearish ? "BEARISH" : "WAIT";
    const tr = document.createElement("tr");
    tr.append(
      cell(index + 1, "rank-cell mono"),
      cell(coin.symbol || "—", "asset-cell"),
      cell(money(coin.price_inr), "mono"),
      cell(num(coin.rsi), "mono"),
      cell(`${num(coin.momentum_3)}%`, `mono ${Number(coin.momentum_3) >= 0 ? "positive" : "negative"}`),
      cell(`${num(coin.momentum_6)}%`, `mono ${Number(coin.momentum_6) >= 0 ? "positive" : "negative"}`),
      cell(`${num(coin.volume_ratio)}x`, "mono"),
      cell(num(coin.score), "mono"),
      cell(signal, coin.bullish ? "positive signal" : coin.bearish ? "negative signal" : "signal")
    );
    body.appendChild(tr);
  });
}
function renderTrades() {
  const body = document.getElementById("trades");
  if (!body) return;
  const trades = (state.trades || []).slice(0, 50);
  if (!trades.length) return emptyRow(body, 8, "No trades yet.");
  body.innerHTML = "";
  trades.forEach(t => {
    const pnl = Number(t.pnl_inr || 0);
    const tr = document.createElement("tr");
    tr.append(
      cell(formatTime(t.time), "mono"),
      cell(t.symbol || "—", "asset-cell"),
      cell(t.side || "—", t.side === "BUY" ? "positive" : "negative"),
      cell(money(t.price_inr), "mono"),
      cell(num(t.qty, 8), "mono"),
      cell(money(t.fee_inr), "mono"),
      cell(money(pnl), `mono ${pnl > 0 ? "positive" : pnl < 0 ? "negative" : ""}`),
      cell(t.reason || "—")
    );
    body.appendChild(tr);
  });
}
function renderProtection() {
  const btc = get(state, ["btc_protection", "btc_guard", "btc_status"], null);
  const btcText = typeof btc === "object" && btc ? get(btc, ["status", "message", "state"], "Protection data received") : btc;
  const btcDetail = typeof btc === "object" && btc ? get(btc, ["reason", "detail", "change_5m"], "BTC guard details received") : get(state, ["btc_protection_reason", "btc_guard_detail"], "BTC risk data not supplied by bot.");
  const emergency = Boolean(get(state, ["emergency_square_off", "risk.emergency_square_off"], false));
  const squareReason = get(state, ["square_off_reason", "force_square_off_reason", "risk.square_off_reason"], "");
  const squareDone = Boolean(get(state, ["square_off_completed", "force_square_off_completed"], false));
  const halted = Boolean(get(state, ["trading_halted", "risk.trading_halted"], false));
  const squareText = emergency ? "Emergency protection triggered" : squareDone ? "Square-off completed" : halted ? "Trading halted" : "No square-off reported";
  set("btcGuard", btcText == null ? "Waiting for BTC protection data" : String(btcText));
  set("btcGuardDetail", String(btcDetail));
  setBadge("btcGuardBadge", btc == null ? "NO DATA" : (emergency ? "TRIGGERED" : "REPORTED"), emergency ? "danger" : btc == null ? "neutral" : "safe");
  set("squareStatus", squareText);
  set("squareReason", squareReason || "No force square-off reason reported.");
  setBadge("squareBadge", emergency || halted ? "HALTED" : squareDone ? "COMPLETE" : "CLEAR", emergency || halted ? "danger" : squareDone ? "safe" : "neutral");
  const session = get(state, ["session_status", "session.state"], "Session data unavailable");
  const sessionEnd = get(state, ["session_end", "session_end_at", "session.end_time"], "—");
  set("sessionStatus", String(session));
  set("sessionDetail", `Session end: ${formatTime(sessionEnd)}`);
  setBadge("sessionBadge", String(session).toUpperCase().includes("RUN") ? "RUNNING" : "STATUS", String(session).toUpperCase().includes("RUN") ? "safe" : "neutral");
}
function renderDashboard() {
  if (!state || typeof state !== "object") return;
  const cash = Number(state.available_balance_inr ?? state.cash_inr ?? 0);
  const equity = Number(state.equity_inr || 0);
  const initial = Number(state.initial_balance_inr || 10000);
  const totalPnl = Number(state.total_pnl_inr || 0);
  const realized = Number(state.realized_pnl_inr || 0);
  const unrealized = Number(state.unrealized_pnl_inr || 0);
  set("equity", money(equity));
  set("totalPnl", money(totalPnl));
  set("cash", money(cash));
  set("realized", money(realized));
  set("unrealized", money(unrealized));
  set("fees", money(state.total_fees_inr));
  colorize("totalPnl", totalPnl);
  colorize("realized", realized);
  colorize("unrealized", unrealized);
  const pct = initial ? totalPnl / initial * 100 : 0;
  set("pnlPct", `${pct >= 0 ? "+" : ""}${num(pct)}% since start`);
  set("winRate", `${num(state.win_rate)}%`);
  set("tradeCount", `${state.completed_trades ?? state.total_trades ?? 0} closed trades`);
  set("scannedCoins", state.scanned_coins ?? "—");
  set("totalTrades", state.total_trades ?? 0);
  set("completedTrades", state.completed_trades ?? 0);
  set("winningTrades", state.winning_trades ?? 0);
  set("losingTrades", state.losing_trades ?? 0);
  set("strategy", state.strategy || "Multi-Coin Momentum");
  set("interval", state.interval || "5m");
  set("exchangeRate", state.usdt_inr == null ? "—" : money(state.usdt_inr));
  set("slConfig", state.stop_loss_pct == null ? "Bot-defined" : `${num(Number(state.stop_loss_pct) * 100)}%`);
  set("targetConfig", state.take_profit_pct == null ? "Dynamic / bot-defined" : `${num(Number(state.take_profit_pct) * 100)}%`);
  set("updated", `Updated ${formatTime(state.updated_at)}`);
  set("botMessage", state.status || "Paper bot data connected.");
  set("botStatus", "PAPER DATA CONNECTED");
  set("dataStatus", "Connected");
  setBadge("statusDot", "", "safe");
  renderPositions();
  renderMomentum();
  renderTrades();
  renderProtection();
}
async function loadDashboard() {
  if (requestInFlight) return;
  requestInFlight = true;
  try {
    const response = await fetch(`${DATA_URL}?t=${Date.now()}`, { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status} — trading_data.json unavailable`);
    const data = await response.json();
    if (!data || typeof data !== "object" || Array.isArray(data)) throw new Error("Invalid trading data format");
    state = data;
    renderDashboard();
    const dot = document.getElementById("statusDot");
    if (dot) dot.className = "status-dot online";
  } catch (error) {
    set("botStatus", "DATA CONNECTION ERROR");
    set("dataStatus", "Connection error");
    set("botMessage", error.message);
    const dot = document.getElementById("statusDot");
    if (dot) dot.className = "status-dot offline";
  } finally {
    requestInFlight = false;
  }
}
loadDashboard();
setInterval(loadDashboard, 1000);
