"use strict";

// =====================================
// CONFIGURATION
// =====================================

const DATA_URL = "./data/trading_data.json";
const REFRESH_INTERVAL = 1000;
const MAX_OPEN_POSITIONS = 1;

let isLoading = false;


// =====================================
// BASIC HELPERS
// =====================================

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
    return String(value ?? "").replace(/[&<>"']/g, function (char) {
        const map = {
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#39;"
        };

        return map[char];
    });
}

function setText(id, value) {
    const node = el(id);

    if (node) {
        node.textContent = value;
    }
}

function formatTime(value) {
    if (!value) return "--";

    const date = new Date(value);

    if (isNaN(date.getTime())) {
        return String(value);
    }

    return date.toLocaleString("en-IN");
}

function duration(seconds) {
    const total = Math.max(0, Math.floor(num(seconds)));

    const minutes = Math.floor(total / 60);
    const remainingSeconds = total % 60;

    return (
        String(minutes).padStart(2, "0") +
        ":" +
        String(remainingSeconds).padStart(2, "0") +
        " / 30:00"
    );
}


// =====================================
// PROFIT AND LOSS COLORS
// =====================================

function setPNL(id, value) {
    const node = el(id);

    if (!node) return;

    const amount = num(value);

    node.textContent = money(amount);

    node.classList.remove("positive", "negative");

    node.classList.add(
        amount >= 0 ? "positive" : "negative"
    );
}


// =====================================
// BOT STATUS
// =====================================

function updateStatus(data) {
    const status = data.bot_status || "UNKNOWN";

    setText("botStatus", status);

    const dot = el("statusDot");

    if (dot) {
        dot.classList.remove("online", "offline");

        dot.classList.add(
            status === "RUNNING" ? "online" : "offline"
        );
    }

    setText(
        "sessionStatus",
        data.session_status || "--"
    );

    setText(
        "botError",
        data.error || "None"
    );
}


// =====================================
// ACCOUNT INFORMATION
// =====================================

function updateAccount(data) {
    const account = data.account || {};
    const config = data.config || {};

    setText(
        "startingCapital",
        money(config.initial_balance_inr ?? data.initial_balance ?? 10000)
    );

    setText(
        "equity",
        money(account.equity_inr)
    );

    setText(
        "cash",
        money(account.cash_inr)
    );

    setPNL(
        "totalPnl",
        account.total_pnl_inr
    );

    setPNL(
        "realisedPnl",
        account.realised_pnl_inr
    );

    setPNL(
        "unrealisedPnl",
        account.unrealised_pnl_inr
    );

    setText(
        "fees",
        money(account.total_fees_inr)
    );
}


// =====================================
// TRADING RULES
// =====================================

function updateRules(data) {
    const config = data.config || {};
    const market = data.market || {};

    const maxPositions =
        config.max_open_positions ?? MAX_OPEN_POSITIONS;

    setText("maxPositions", maxPositions);

    const btcTrend =
        market.btc_trend ||
        data.btc_trend ||
        "DATA UNAVAILABLE";

    setText("btcTrend", btcTrend);

    const btc = el("btcTrend");

    if (btc) {
        btc.classList.remove("positive", "negative");

        if (btcTrend === "BULLISH") {
            btc.classList.add("positive");
        }

        if (btcTrend === "BEARISH") {
            btc.classList.add("negative");
        }
    }

    const shield = el("shieldStatus");

    if (shield) {
        const active = Boolean(config.profit_shield);

        shield.textContent = active ? "ACTIVE" : "INACTIVE";

        shield.className =
            "badge " + (active ? "green" : "red");
    }
}


// =====================================
// OPEN POSITIONS
// =====================================

function updatePositions(data) {
    const positions = Array.isArray(data.positions)
        ? data.positions
        : [];

    const maxPositions =
        num(data.config?.max_open_positions) || MAX_OPEN_POSITIONS;

    setText(
        "positionCount",
        positions.length + " / " + maxPositions
    );

    const body = el("positionsBody");

    if (!body) return;

    if (positions.length === 0) {
        body.innerHTML =
            '<tr><td colspan="10">No Open Position</td></tr>';

        return;
    }

    body.innerHTML = positions.map(function (position) {
        const pnl = num(position.unrealised_pnl_inr);
        const loss = num(position.loss_duration_seconds);

        const pnlClass = pnl >= 0 ? "positive" : "negative";

        const lossClass = loss > 0 ? "negative" : "positive";

        return `
            <tr>
                <td>
                    <strong>${escapeHTML(position.symbol)}</strong>
                </td>

                <td>
                    ${escapeHTML(position.strategy || "MOMENTUM")}
                </td>

                <td>
                    ${money(position.entry_price_inr)}
                </td>

                <td>
                    ${money(position.current_price_inr)}
                </td>

                <td>
                    ${money(position.target_price_inr)}
                </td>

                <td>
                    ${money(position.stop_loss_price_inr)}
                </td>

                <td>
                    ${
                        num(position.trailing_stop_inr) > 0
                            ? money(position.trailing_stop_inr)
                            : "--"
                    }
                </td>

                <td>
                    ${
                        num(position.locked_profit_pct) > 0
                            ? fixed(position.locked_profit_pct) + "%"
                            : "Not locked"
                    }
                </td>

                <td class="${pnlClass}">
                    ${money(pnl)}
                </td>

                <td class="${lossClass}">
                    ${
                        loss > 0
                            ? duration(loss)
                            : "00:00 / 30:00"
                    }
                </td>
            </tr>
        `;
    }).join("");
}


// =====================================
// MOMENTUM STRATEGY
// =====================================

function updateStrategy(data) {
    const stats = data.strategy_stats || {};
    const momentum = stats.momentum || {};

    setText(
        "momentumTrades",
        momentum.trades ?? 0
    );

    setPNL(
        "momentumPnl",
        momentum.realised_pnl_inr
    );
}


// =====================================
// MARKET WATCHLIST
// =====================================

function updateWatchlist(data) {
    const coins = Array.isArray(data.market_watchlist)
        ? data.market_watchlist
        : [];

    const bullish = coins
        .filter(function (coin) {
            return String(coin.trend || "")
                .toUpperCase()
                .includes("BULL");
        })
        .slice(0, 5);

    const bearish = coins
        .filter(function (coin) {
            return String(coin.trend || "")
                .toUpperCase()
                .includes("BEAR");
        })
        .slice(0, 5);


    function renderCoins(list, bodyId, label, className) {
        const body = el(bodyId);

        if (!body) return;

        if (list.length === 0) {
            body.innerHTML =
                `<tr><td colspan="3">No ${label} Coins</td></tr>`;

            return;
        }

        body.innerHTML = list.map(function (coin) {
            return `
                <tr>
                    <td>
                        <strong>${escapeHTML(coin.symbol)}</strong>
                    </td>

                    <td>
                        ${money(coin.price_inr ?? coin.price)}
                    </td>

                    <td class="${className}">
                        ${label}
                    </td>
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


// =====================================
// RECENT TRADES
// =====================================

function updateTrades(data) {
    const body = el("tradesBody");

    if (!body) return;

    const trades = Array.isArray(data.trades)
        ? [...data.trades].reverse().slice(0, 30)
        : [];

    if (trades.length === 0) {
        body.innerHTML =
            '<tr><td colspan="8">No Trades Yet</td></tr>';

        return;
    }

    body.innerHTML = trades.map(function (trade) {
        const pnl = num(trade.net_pnl_inr);

        const pnlClass =
            pnl >= 0 ? "positive" : "negative";

        return `
            <tr>
                <td>
                    ${formatTime(trade.time)}
                </td>

                <td>
                    <strong>${escapeHTML(trade.symbol)}</strong>
                </td>

                <td>
                    ${escapeHTML(trade.strategy || "MOMENTUM")}
                </td>

                <td>
                    ${escapeHTML(trade.side || "LONG")}
                </td>

                <td>
                    ${money(trade.entry_price_inr)}
                </td>

                <td>
                    ${money(trade.exit_price_inr)}
                </td>

                <td class="${pnlClass}">
                    ${money(pnl)}
                </td>

                <td>
                    ${escapeHTML(trade.reason || "--")}
                </td>
            </tr>
        `;
    }).join("");
}


// =====================================
// BOT INFORMATION
// =====================================

function updateInfo(data) {
    setText(
        "lastUpdate",
        formatTime(data.updated_at)
    );

    setText(
        "lastScan",
        formatTime(data.last_scan)
    );

    if (!data.updated_at) {
        setText("marketFreshness", "No data");
        return;
    }

    const timestamp = new Date(data.updated_at).getTime();

    if (!Number.isFinite(timestamp)) {
        setText("marketFreshness", "Invalid timestamp");
        return;
    }

    const age = Math.max(
        0,
        Math.floor((Date.now() - timestamp) / 1000)
    );

    if (age <= 10) {
        setText(
            "marketFreshness",
            "JSON updated " + age + "s ago"
        );
    } else {
        setText(
            "marketFreshness",
            "STALE: " + age + "s old"
        );
    }
}


// =====================================
// RENDER ALL DASHBOARD DATA
// =====================================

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


// =====================================
// LOAD JSON
// =====================================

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

        setText(
            "botStatus",
            "DATA CONNECTION ERROR"
        );

        setText(
            "botError",
            error.message || "Connection Error"
        );

        setText(
            "marketFreshness",
            "Connection Error"
        );

        const dot = el("statusDot");

        if (dot) {
            dot.className = "dot offline";
        }

    } finally {
        isLoading = false;
    }
}


// =====================================
// START DASHBOARD
// =====================================

loadDashboard();

setInterval(
    loadDashboard,
    REFRESH_INTERVAL
);