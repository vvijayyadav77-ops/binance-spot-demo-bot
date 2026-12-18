/* =====================================
   PROFIT SHIELD DASHBOARD
===================================== */

const DATA_URL = "./data/trading_data.json";

const REFRESH_INTERVAL = 5000;


/* =====================================
   HELPERS
===================================== */

function money(value) {

    return "₹" + Number(value || 0).toLocaleString(
        "en-IN",
        {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2
        }
    );

}


function number(value, digits = 4) {

    return Number(value || 0).toLocaleString(
        "en-IN",
        {
            maximumFractionDigits: digits
        }
    );

}


function setText(id, value) {

    const element = document.getElementById(id);

    if (element) {

        element.textContent = value;

    }

}


function pnlClass(value) {

    return Number(value) >= 0
        ? "profit"
        : "loss";

}


function formatTime(value) {

    if (!value) return "--";

    const date = new Date(value);

    if (isNaN(date.getTime())) return value;

    return date.toLocaleString("en-IN", {
        timeZone: "Asia/Kolkata"
    });

}


function safe(value) {

    return String(value ?? "")
        .replace(/[&<>"']/g, character => ({
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#39;"
        })[character]);

}


/* =====================================
   ACCOUNT
===================================== */

function updateAccount(data) {

    const account = data.account || {};

    setText(
        "startingCapital",
        money(10000)
    );

    setText(
        "cash",
        money(account.cash_inr)
    );

    setText(
        "invested",
        money(account.invested_inr)
    );

    setText(
        "equity",
        money(account.equity_inr)
    );

    setText(
        "realised",
        money(account.realised_pnl_inr)
    );

    setText(
        "unrealised",
        money(account.unrealised_pnl_inr)
    );

    setText(
        "totalPnl",
        money(account.total_pnl_inr)
    );

    setText(
        "fees",
        money(account.total_fees_inr)
    );

    setText(
        "peakEquity",
        money(account.peak_equity_inr)
    );

    document.getElementById("totalPnl").className =
        pnlClass(account.total_pnl_inr);

    document.getElementById("realised").className =
        pnlClass(account.realised_pnl_inr);

    document.getElementById("unrealised").className =
        pnlClass(account.unrealised_pnl_inr);

}


/* =====================================
   BOT STATUS
===================================== */

function updateStatus(data) {

    const config = data.config || {};

    setText(
        "botStatus",
        data.bot_status || "UNKNOWN"
    );

    setText(
        "lastUpdated",
        "Updated: " + formatTime(data.updated_at)
    );

    setText(
        "momentumStatus",
        config.momentum_strategy === false ? "OFF" : "ON"
    );

    setText(
        "reversalStatus",
        config.reversal_strategy === false ? "OFF" : "ON"
    );

    setText(
        "shieldStatus",
        config.profit_shield ? "ON" : "OFF"
    );

    setText(
        "btcProtection",
        config.btc_market_filter ? "ON" : "OFF"
    );

    setText(
        "lossProtection",
        config.continuous_loss_exit_minutes
            ? config.continuous_loss_exit_minutes + " MIN"
            : "OFF"
    );

    setText(
        "weakExit",
        config.profit_weakness_exit ? "ON" : "OFF"
    );

    setText(
        "sessionStatus",
        data.session_status || "UNKNOWN"
    );

    setText(
        "sessionStart",
        formatTime(data.session_start)
    );

    setText(
        "lastScan",
        formatTime(data.last_scan)
    );

}


/* =====================================
   BTC MARKET
===================================== */

function updateBTC(data) {

    const trend = data.btc_trend || "UNKNOWN";

    const element = document.getElementById("btcTrend");

    element.textContent = trend;

    element.className = trend === "BEARISH"
        ? "loss"
        : "profit";

    setText(
        "btcMessage",
        trend === "BEARISH"
            ? "BTC Protection: New Entries Paused"
            : "BTC Market Filter Active"
    );

}


/* =====================================
   OPEN POSITIONS
===================================== */

function updatePositions(data) {

    const positions = data.positions || [];

    const table = document.getElementById(
        "positionsTable"
    );

    if (!positions.length) {

        table.innerHTML = `
            <tr>
                <td colspan="10">
                    No Open Positions
                </td>
            </tr>
        `;

        return;

    }

    table.innerHTML = positions.map(position => {

        const pnl = Number(
            position.unrealised_pnl_inr || 0
        );

        return `

        <tr>

            <td>${safe(position.symbol)}</td>

            <td>${safe(position.strategy)}</td>

            <td>
                ${money(position.entry_price_inr)}
            </td>

            <td>
                ${money(position.current_price_inr)}
            </td>

            <td>
                ${money(position.margin_inr)}
            </td>

            <td>
                ${money(position.target_price_inr)}
            </td>

            <td>
                ${money(position.stop_loss_price_inr)}
            </td>

            <td>
                ${money(position.trailing_stop_inr)}
            </td>

            <td class="${pnlClass(pnl)}">
                ${money(pnl)}
            </td>

            <td>
                ${position.profit_shield_active
                    ? '<span class="profit">ACTIVE</span>'
                    : '<span class="neutral">WAITING</span>'}
            </td>

        </tr>

        `;

    }).join("");

}


/* =====================================
   MARKET WATCHLIST
===================================== */

function updateWatchlist(data) {

    const watchlist = data.market_watchlist || [];

    const bullish = watchlist.filter(
        item => item.trend === "BULLISH"
    );

    const bearish = watchlist.filter(
        item => item.trend === "BEARISH"
    );

    function createRows(items) {

        if (!items.length) {

            return `
                <tr>
                    <td colspan="4">No Data</td>
                </tr>
            `;

        }

        return items.map(item => `

            <tr>

                <td>${safe(item.symbol)}</td>

                <td>${money(item.price_inr)}</td>

                <td>${number(item.rsi, 2)}</td>

                <td class="${
                    item.volume_confirmed
                    ? "profit"
                    : "neutral"
                }">

                    ${
                        item.volume_confirmed
                        ? "CONFIRMED"
                        : "NORMAL"
                    }

                </td>

            </tr>

        `).join("");

    }

    document.getElementById(
        "bullishTable"
    ).innerHTML = createRows(bullish);

    document.getElementById(
        "bearishTable"
    ).innerHTML = createRows(bearish);

}


/* =====================================
   TRADE HISTORY
===================================== */

function updateTrades(data) {

    const trades = [...(data.trades || [])].reverse();

    const table = document.getElementById(
        "tradesTable"
    );

    if (!trades.length) {

        table.innerHTML = `
            <tr>
                <td colspan="10">
                    No Trades Yet
                </td>
            </tr>
        `;

        return;

    }

    table.innerHTML = trades.map(trade => {

        const pnl = Number(trade.net_pnl_inr || 0);

        return `

        <tr>

            <td>${formatTime(trade.time)}</td>

            <td>${safe(trade.symbol)}</td>

            <td>${safe(trade.strategy)}</td>

            <td>${safe(trade.side)}</td>

            <td>${money(trade.entry_price_inr)}</td>

            <td>${money(trade.exit_price_inr)}</td>

            <td>${money(trade.gross_pnl_inr)}</td>

            <td class="${pnlClass(pnl)}">
                ${money(pnl)}
            </td>

            <td>${money(trade.fees_inr)}</td>

            <td>${safe(trade.reason)}</td>

        </tr>

        `;

    }).join("");

}


/* =====================================
   DASHBOARD UPDATE
===================================== */

function updateDashboard(data) {

    updateAccount(data);

    updateStatus(data);

    updateBTC(data);

    updatePositions(data);

    updateWatchlist(data);

    updateTrades(data);

}


/* =====================================
   FETCH JSON
===================================== */

let isFetching = false;

async function fetchDashboard() {

    if (isFetching) return;

    isFetching = true;

    try {

        const response = await fetch(
            DATA_URL + "?t=" + Date.now(),
            {
                cache: "no-store"
            }
        );

        if (!response.ok) {

            throw new Error(
                "JSON HTTP Error: " + response.status
            );

        }

        const data = await response.json();

        updateDashboard(data);

    }

    catch (error) {

        console.error(
            "Dashboard Error:",
            error
        );

        setText(
            "botStatus",
            "DATA ERROR"
        );

    }

    finally {

        isFetching = false;

    }

}


/* =====================================
   AUTO REFRESH
===================================== */

fetchDashboard();

setInterval(
    fetchDashboard,
    REFRESH_INTERVAL
);