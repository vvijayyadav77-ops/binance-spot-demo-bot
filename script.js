"use strict";

const DATA_URL = "./data/trading_data.json";
const REFRESH_INTERVAL = 1000;
const MAX_OPEN_POSITIONS = 1;

let isLoading = false;

function el(id) {
return document.getElementById(id);
}

function num(value) {
const n = Number(value);
return Number.isFinite(n) ? n : 0;
}

function money(value) {
return "₹" + num(value).toLocaleString("en-IN", {
minimumFractionDigits: 2,
maximumFractionDigits: 2
});
}

function fixed(value) {
return num(value).toFixed(2);
}

function escapeHTML(value) {
return String(value ?? "").replace(/[&<>"']/g, char => ({
"&": "&",
"<": "<",
">": ">",
'"': """,
"'": "'"
})[char]);
}

function setText(id, value) {
const node = el(id);
if (node) node.textContent = value;
}

function formatTime(value) {
if (!value) return "--";

const date = new Date(value);

return isNaN(date.getTime())
    ? String(value)
    : date.toLocaleString("en-IN");

}

function duration(seconds) {
const total = Math.max(0, Math.floor(num(seconds)));
const minutes = Math.floor(total / 60);
const remaining = total % 60;

return (
    String(minutes).padStart(2, "0") +
    ":" +
    String(remaining).padStart(2, "0") +
    " / 30:00"
);

}

function setPNL(id, value) {
const node = el(id);
if (!node) return;

const amount = num(value);

node.textContent = money(amount);
node.classList.remove("positive", "negative");
node.classList.add(amount >= 0 ? "positive" : "negative");

}

function updateStatus(data) {
const status = data.bot_status ||
data.dashboard?.bot_status ||
data.session_status ||
"UNKNOWN";

setText("botStatus", status);
setText("sessionStatus", data.session_status || "--");
setText("botError", data.error || "None");

const dot = el("statusDot");

if (dot) {
    dot.classList.remove("online", "offline");
    dot.classList.add(
        ["RUNNING", "POSITION OPEN"].includes(status)
            ? "online"
            : "offline"
    );
}

}

function updateAccount(data) {
const account = data.dashboard || data.account || {};

const capital = data.initial_balance_inr ??
    data.config?.initial_balance_inr ??
    account.capital_inr ??
    10000;

setText("startingCapital", money(capital));
setText("equity", money(account.equity_inr));
setText("cash", money(data.cash_inr ?? account.cash_inr));

const realised = data.realised_pnl_inr ??
    account.realised_pnl_inr;

const unrealised = account.unrealised_pnl_inr ?? 0;

setPNL("realisedPnl", realised);
setPNL("unrealisedPnl", unrealised);

const total = num(realised) + num(unrealised);
setPNL("totalPnl", total);

setText(
    "fees",
    money(data.total_fees_inr ?? account.total_fees_inr)
);

}

function updateRules(data) {
setText(
"maxPositions",
data.config?.max_open_positions ?? MAX_OPEN_POSITIONS
);

const market = data.market || {};

const btcTrend = market.btc_trend ||
    data.btc_market ||
    data.btc_trend ||
    "--";

setText("btcTrend", btcTrend);

const btc = el("btcTrend");

if (btc) {
    btc.classList.remove("positive", "negative");

    if (btcTrend.includes("BULL")) {
        btc.classList.add("positive");
    } else if (btcTrend.includes("BEAR")) {
        btc.classList.add("negative");
    }
}

const active = Boolean(
    data.config?.profit_shield ??
    data.profit_shield ??
    true
);

const shield = el("shieldStatus");

if (shield) {
    shield.textContent = active ? "ACTIVE" : "INACTIVE";
    shield.className = "badge " + (active ? "green" : "red");
}

}

function updatePositions(data) {
const account = data.dashboard || {};

const positions = Array.isArray(account.positions)
    ? account.positions
    : Array.isArray(data.positions)
        ? data.positions
        : [];

const maxPositions =
    num(data.config?.max_open_positions) || MAX_OPEN_POSITIONS;

setText("positionCount", positions.length + " / " + maxPositions);

const body = el("positionsBody");
if (!body) return;

if (!positions.length) {
    body.innerHTML =
        '<tr><td colspan="13">No Open Position</td></tr>';
    return;
}

body.innerHTML = positions.map(position => {
    const entry = num(position.entry_price_inr);
    const current = num(position.current_price_inr);
    const quantity = num(position.quantity);

    const investment = num(position.investment_inr);
    const currentValue = num(position.current_value_inr) ||
        current * quantity;

    const pnl = Number.isFinite(Number(position.unrealised_pnl_inr))
        ? num(position.unrealised_pnl_inr)
        : currentValue - investment;

    const pnlPct = Number.isFinite(Number(position.pnl_pct))
        ? num(position.pnl_pct)
        : investment > 0
            ? pnl / investment * 100
            : 0;

    const pnlClass = pnl >= 0 ? "positive" : "negative";
    const loss = num(position.loss_duration_seconds);

    return `
        <tr>
            <td><strong>${escapeHTML(position.symbol)}</strong></td>
            <td>${escapeHTML(position.strategy || "MOMENTUM")}</td>
            <td>${money(entry)}</td>
            <td>${money(current)}</td>
            <td>${money(investment)}</td>
            <td>${money(currentValue)}</td>
            <td>${money(position.target_price_inr)}</td>
            <td>${money(position.stop_loss_price_inr)}</td>
            <td>${
                num(position.trailing_stop_inr) > 0
                    ? money(position.trailing_stop_inr)
                    : "--"
            }</td>
            <td>${
                num(position.locked_profit_pct) > 0
                    ? fixed(position.locked_profit_pct) + "%"
                    : "Not locked"
            }</td>
            <td class="${pnlClass}">${money(pnl)}</td>
            <td class="${pnlClass}">${fixed(pnlPct)}%</td>
            <td>${loss > 0 ? duration(loss) : "--"}</td>
        </tr>
    `;
}).join("");

}

function updateStrategy(data) {
const stats = data.dashboard?.strategy_stats ||
data.strategy_stats || {};

const momentum = stats.momentum || {};

setText(
    "momentumTrades",
    momentum.closed_trades ??
    momentum.trades ??
    momentum.buys ??
    0
);

setPNL(
    "momentumPnl",
    momentum.realised_pnl_inr ?? momentum.pnl_inr
);

}

function updateWatchlist(data) {
const watchlist = data.dashboard?.watchlist ||
data.watchlist ||
{};

const bullish = Array.isArray(watchlist.bullish)
    ? watchlist.bullish.slice(0, 5)
    : [];

const bearish = Array.isArray(watchlist.bearish)
    ? watchlist.bearish.slice(0, 5)
    : [];

const rate = num(
    data.inr_rate ??
    data.dashboard?.inr_rate
);

function renderCoins(list, bodyId, label, className) {
    const body = el(bodyId);
    if (!body) return;

    if (!list.length) {
        body.innerHTML =
            `<tr><td colspan="4">No ${label} Coins Available</td></tr>`;
        return;
    }

    body.innerHTML = list.map(coin => {
        const priceINR = num(coin.price_inr) ||
            num(coin.price_usdt ?? coin.price) * rate;

        return `
            <tr>
                <td><strong>${escapeHTML(coin.symbol)}</strong></td>
                <td>${money(priceINR)}</td>
                <td>${fixed(coin.rsi)}</td>
                <td class="${className}">${label}</td>
            </tr>
        `;
    }).join("");
}

renderCoins(
    bullish,
    "bullishCoinsBody",
    "BULLISH",
    "positive"
);

renderCoins(
    bearish,
    "bearishCoinsBody",
    "BEARISH",
    "negative"
);

}

function updateTrades(data) {
const body = el("tradesBody");
if (!body) return;

const trades = data.dashboard?.trades ||
    data.trades ||
    [];

const recent = [...trades].reverse().slice(0, 30);

if (!recent.length) {
    body.innerHTML =
        '<tr><td colspan="8">No Trades Yet</td></tr>';
    return;
}

body.innerHTML = recent.map(trade => {
    const pnl = num(trade.net_pnl_inr);
    const pnlClass = pnl >= 0 ? "positive" : "negative";

    return `
        <tr>
            <td>${formatTime(trade.date_time || trade.time)}</td>
            <td><strong>${escapeHTML(trade.symbol)}</strong></td>
            <td>${escapeHTML(trade.strategy || "MOMENTUM")}</td>
            <td>${escapeHTML(trade.side || trade.type || "LONG")}</td>
            <td>${money(trade.entry_price_inr ?? trade.price_inr)}</td>
            <td>${money(trade.exit_price_inr)}</td>
            <td class="${pnlClass}">${money(pnl)}</td>
            <td>${escapeHTML(trade.reason || trade.status || "--")}</td>
        </tr>
    `;
}).join("");

}

function updateInfo(data) {
const updated = data.last_update ||
data.updated_at ||
data.dashboard?.last_update;

const scanned = data.last_scan ||
    data.dashboard?.last_scan;

setText("lastUpdate", formatTime(updated));
setText("lastScan", formatTime(scanned));

if (!updated) {
    setText("marketFreshness", "No data");
    return;
}

let timestamp = new Date(updated).getTime();

if (!Number.isFinite(timestamp)) {
    timestamp = 0;
}

if (!timestamp) {
    setText("marketFreshness", "Timestamp unavailable");
    return;
}

const age = Math.max(
    0,
    Math.floor((Date.now() - timestamp) / 1000)
);

setText(
    "marketFreshness",
    age <= 10
        ? "JSON updated " + age + "s ago"
        : "STALE: " + age + "s old"
);

}

function renderDashboard(data) {
updateStatus(data);
updateAccount(data);
updateRules(data);
updatePositions(data);
updateStrategy(data);
updateWatchlist(data);
updateTrades(data);
updateInfo(data);
}

async function loadDashboard() {
if (isLoading) return;

isLoading = true;

try {
    const response = await fetch(
        DATA_URL + "?t=" + Date.now(),
        {
            method: "GET",
            cache: "no-store"
        }
    );

    if (!response.ok) {
        throw new Error("HTTP Error: " + response.status);
    }

    const data = await response.json();

    if (!data || typeof data !== "object") {
        throw new Error("Invalid JSON data");
    }

    renderDashboard(data);

} catch (error) {
    console.error("Dashboard Error:", error);

    setText("botStatus", "DATA CONNECTION ERROR");
    setText("botError", error.message || "Connection Error");
    setText("marketFreshness", "Connection Error");

    const dot = el("statusDot");

    if (dot) {
        dot.className = "dot offline";
    }

} finally {
    isLoading = false;
}

}

loadDashboard();

setInterval(loadDashboard, REFRESH_INTERVAL);