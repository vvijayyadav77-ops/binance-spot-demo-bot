const DATA_URL = "./data/trading_data.json";
const REFRESH_INTERVAL = 1000;

let lastSuccessfulUpdate = null;


// =====================================
// FORMATTERS
// =====================================

function money(value) {

    return "₹" + Number(value || 0).toLocaleString(
        "en-IN",
        {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2
        }
    );

}


function number(value) {

    return Number(value || 0).toFixed(2);

}


function setPNL(element, value) {

    const el = document.getElementById(element);

    if (!el) return;

    const pnl = Number(value || 0);

    el.textContent = money(pnl);

    el.classList.remove("positive", "negative");

    el.classList.add(
        pnl >= 0 ? "positive" : "negative"
    );

}


function formatTime(value) {

    if (!value) return "--";

    const date = new Date(value);

    if (isNaN(date.getTime())) {
        return value;
    }

    return date.toLocaleString("en-IN");

}


function getElement(id) {

    return document.getElementById(id);

}


// =====================================
// STATUS
// =====================================

function updateStatus(data) {

    const status = data.bot_status || "UNKNOWN";

    getElement("botStatus").textContent = status;

    const dot = getElement("statusDot");

    dot.className = "dot";

    dot.classList.add(
        status === "RUNNING" ? "online" : "offline"
    );

    getElement("sessionStatus").textContent =
        data.session_status || "--";

}


// =====================================
// ACCOUNT
// =====================================

function updateAccount(data) {

    const account = data.account || {};

    getElement("equity").textContent =
        money(account.equity_inr);

    getElement("cash").textContent =
        money(account.cash_inr);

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

    getElement("fees").textContent =
        money(account.total_fees_inr);

}


// =====================================
// PROFIT SHIELD
// =====================================

function updateShield(data) {

    const account = data.account || {};
    const config = data.config || {};

    const peak = Number(
        account.peak_equity_inr || 0
    );

    const equity = Number(
        account.equity_inr || 0
    );

    getElement("peakEquity").textContent =
        money(peak);

    let drawdown = 0;

    if (peak > 0) {

        drawdown = (
            (peak - equity) / peak
        ) * 100;

    }

    getElement("drawdown").textContent =
        number(Math.max(0, drawdown)) + "%";

    const positions = data.positions || [];

    const protectedCount = positions.filter(
        p => p.profit_shield_active === true
    ).length;

    getElement("protectedPositions").textContent =
        protectedCount;

    const shield = getElement("shieldStatus");

    const shieldActive =
        config.profit_shield === true;

    shield.textContent =
        shieldActive ? "ACTIVE" : "INACTIVE";

    shield.className =
        shieldActive ? "badge green" : "badge red";


    // BTC TREND

    const btc = getElement("btcTrend");

    const btcMode =
        data.market?.btc_trend ||
        data.btc_trend ||
        "DATA UNAVAILABLE";

    btc.textContent = btcMode;

    btc.className = "";

    if (btcMode === "BEARISH") {

        btc.classList.add("negative");

    } else if (btcMode === "BULLISH") {

        btc.classList.add("positive");

    }

}


// =====================================
// OPEN POSITIONS
// =====================================

function updatePositions(data) {

    const positions = data.positions || [];

    const config = data.config || {};

    const maxPositions =
        config.max_open_positions || 3;

    getElement("positionCount").textContent =
        positions.length + " / " + maxPositions;

    const tbody = getElement("positionsBody");

    if (!positions.length) {

        tbody.innerHTML = `
            <tr>
                <td colspan="9">No Open Positions</td>
            </tr>
        `;

        return;

    }

    tbody.innerHTML = positions.map(p => {

        const pnl = Number(
            p.unrealised_pnl_inr || 0
        );

        const locked = Number(
            p.locked_profit_pct || 0
        );

        return `

        <tr>

            <td>
                <strong>${escapeHTML(p.symbol)}</strong>
            </td>

            <td>
                ${escapeHTML(p.strategy)}
            </td>

            <td>${money(p.entry_price_inr)}</td>

            <td>${money(p.current_price_inr)}</td>

            <td>${money(p.target_price_inr)}</td>

            <td>${money(p.stop_loss_price_inr)}</td>

            <td>${money(p.trailing_stop_inr)}</td>

            <td>
                ${locked > 0
                    ? number(locked) + "%"
                    : "Not Locked"}
            </td>

            <td class="${pnl >= 0 ? "positive" : "negative"}">
                ${money(pnl)}
            </td>

        </tr>

        `;

    }).join("");

}


// =====================================
// STRATEGIES
// =====================================

function updateStrategies(data) {

    const stats = data.strategy_stats || {};

    // SUPERTREND

    const supertrend = stats.supertrend || {};

    getElement("supertrendTrades").textContent =
        supertrend.trades || 0;

    setPNL(
        "supertrendPnl",
        supertrend.realised_pnl_inr
    );


    // DONCHIAN

    const donchian = stats.donchian || {};

    getElement("donchianTrades").textContent =
        donchian.trades || 0;

    setPNL(
        "donchianPnl",
        donchian.realised_pnl_inr
    );

}


// =====================================
// MARKET WATCHLIST
// =====================================

function updateWatchlist(data) {

    const watchlist =
        data.market_watchlist ||
        data.watchlist ||
        [];

    const bullishBody =
        getElement("bullishCoinsBody");

    const bearishBody =
        getElement("bearishCoinsBody");


    const bullish = watchlist.filter(coin => {

        const trend = String(
            coin.trend || coin.supertrend || ""
        ).toUpperCase();

        return trend.includes("BULL");

    }).slice(0, 5);


    const bearish = watchlist.filter(coin => {

        const trend = String(
            coin.trend || coin.supertrend || ""
        ).toUpperCase();

        return trend.includes("BEAR");

    }).slice(0, 5);


    // BULLISH COINS

    if (!bullish.length) {

        bullishBody.innerHTML = `
            <tr>
                <td colspan="3">No Bullish Coins</td>
            </tr>
        `;

    } else {

        bullishBody.innerHTML = bullish.map(coin => {

            return `

            <tr>

                <td>
                    <strong>${escapeHTML(coin.symbol)}</strong>
                </td>

                <td>${money(coin.price_inr || coin.price)}</td>

                <td class="positive">
                    BULLISH
                </td>

            </tr>

            `;

        }).join("");

    }


    // BEARISH COINS

    if (!bearish.length) {

        bearishBody.innerHTML = `
            <tr>
                <td colspan="3">No Bearish Coins</td>
            </tr>
        `;

    } else {

        bearishBody.innerHTML = bearish.map(coin => {

            return `

            <tr>

                <td>
                    <strong>${escapeHTML(coin.symbol)}</strong>
                </td>

                <td>${money(coin.price_inr || coin.price)}</td>

                <td class="negative">
                    BEARISH
                </td>

            </tr>

            `;

        }).join("");

    }

}


// =====================================
// RECENT TRADES
// =====================================

function updateTrades(data) {

    const trades = [
        ...(data.trades || [])
    ].reverse().slice(0, 30);

    const tbody = getElement("tradesBody");

    if (!trades.length) {

        tbody.innerHTML = `
            <tr>
                <td colspan="8">No Trades Yet</td>
            </tr>
        `;

        return;

    }

    tbody.innerHTML = trades.map(t => {

        const pnl = Number(
            t.net_pnl_inr || 0
        );

        return `

        <tr>

            <td>${formatTime(t.time)}</td>

            <td>
                <strong>${escapeHTML(t.symbol)}</strong>
            </td>

            <td>${escapeHTML(t.strategy)}</td>

            <td>${escapeHTML(t.side)}</td>

            <td>${money(t.entry_price_inr)}</td>

            <td>${money(t.exit_price_inr)}</td>

            <td class="${pnl >= 0 ? "positive" : "negative"}">
                ${money(pnl)}
            </td>

            <td>${escapeHTML(t.reason)}</td>

        </tr>

        `;

    }).join("");

}


// =====================================
// BOT INFORMATION
// =====================================

function updateInformation(data) {

    getElement("lastUpdate").textContent =
        formatTime(data.updated_at);

    getElement("lastScan").textContent =
        formatTime(data.last_scan);

    getElement("maxPositions").textContent =
        data.config?.max_open_positions || 3;

}


// =====================================
// SAFE HTML
// =====================================

function escapeHTML(value) {

    return String(value ?? "").replace(
        /[&<>"']/g,

        char => ({

            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#039;"

        })[char]

    );

}


// =====================================
// MAIN DASHBOARD
// =====================================

function renderDashboard(data) {

    updateStatus(data);

    updateAccount(data);

    updateShield(data);

    updatePositions(data);

    updateStrategies(data);

    updateWatchlist(data);

    updateTrades(data);

    updateInformation(data);

}


// =====================================
// FETCH DATA
// =====================================

async function loadDashboard() {

    try {

        const response = await fetch(

            DATA_URL + "?t=" + Date.now(),

            {
                cache: "no-store"
            }

        );

        if (!response.ok) {

            throw new Error(
                "HTTP " + response.status
            );

        }

        const data = await response.json();

        renderDashboard(data);

        lastSuccessfulUpdate = Date.now();

    }

    catch (error) {

        console.error(
            "Dashboard Error:",
            error
        );

        getElement("botStatus").textContent =
            "DATA CONNECTION ERROR";

        getElement("statusDot").className =
            "dot offline";

    }

}


// =====================================
// AUTO REFRESH
// =====================================

loadDashboard();

setInterval(
    loadDashboard,
    REFRESH_INTERVAL
);