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

    el.textContent = money(value);

    el.classList.remove(
        "positive",
        "negative"
    );

    el.classList.add(
        value >= 0 ? "positive" : "negative"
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


// =====================================
// STATUS
// =====================================

function updateStatus(data) {

    const status = data.bot_status || "UNKNOWN";

    document.getElementById(
        "botStatus"
    ).textContent = status;

    const dot = document.getElementById(
        "statusDot"
    );

    dot.className = "dot";

    if (status === "RUNNING") {

        dot.classList.add("online");

    } else {

        dot.classList.add("offline");

    }

    document.getElementById(
        "sessionStatus"
    ).textContent = data.session_status || "--";

}


// =====================================
// ACCOUNT
// =====================================

function updateAccount(data) {

    const account = data.account || {};

    document.getElementById(
        "equity"
    ).textContent = money(
        account.equity_inr
    );

    document.getElementById(
        "cash"
    ).textContent = money(
        account.cash_inr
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

    document.getElementById(
        "fees"
    ).textContent = money(
        account.total_fees_inr
    );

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

    document.getElementById(
        "peakEquity"
    ).textContent = money(peak);

    let drawdown = 0;

    if (peak > 0) {

        drawdown = (
            (peak - equity) / peak
        ) * 100;

    }

    document.getElementById(
        "drawdown"
    ).textContent = number(
        Math.max(0, drawdown)
    ) + "%";

    const positions = data.positions || [];

    const protectedCount = positions.filter(
        p => p.profit_shield_active === true
    ).length;

    document.getElementById(
        "protectedPositions"
    ).textContent = protectedCount;

    const shield = document.getElementById(
        "shieldStatus"
    );

    shield.textContent = config.profit_shield
        ? "ACTIVE"
        : "INACTIVE";

    shield.className = config.profit_shield
        ? "badge green"
        : "badge red";

    // Python bot currently publishes BTC trend
    // only if market fields are added to JSON.

    const btc = document.getElementById(
        "btcTrend"
    );

    const btcMode = data.market?.btc_trend;

    if (btcMode) {

        btc.textContent = btcMode;

        btc.className =
            btcMode === "BEARISH"
                ? "negative"
                : "positive";

    } else {

        btc.textContent = "DATA UNAVAILABLE";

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

    document.getElementById(
        "positionCount"
    ).textContent =
        positions.length + " / " + maxPositions;

    const tbody = document.getElementById(
        "positionsBody"
    );

    if (positions.length === 0) {

        tbody.innerHTML = `
            <tr>
                <td colspan="9">
                    No Open Positions
                </td>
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

            <td><strong>${escapeHTML(p.symbol)}</strong></td>

            <td>${escapeHTML(p.strategy)}</td>

            <td>
                <span class="strategy-tag bullish">
                    LONG
                </span>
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

    const momentum = stats.momentum || {};

    const reversal = stats.reversal || {};

    document.getElementById(
        "momentumTrades"
    ).textContent = momentum.trades || 0;

    document.getElementById(
        "reversalTrades"
    ).textContent = reversal.trades || 0;

    setPNL(
        "momentumPnl",
        momentum.realised_pnl_inr
    );

    setPNL(
        "reversalPnl",
        reversal.realised_pnl_inr
    );

}


// =====================================
// RECENT TRADES
// =====================================

function updateTrades(data) {

    const trades = [
        ...(data.trades || [])
    ].reverse().slice(0, 30);

    const tbody = document.getElementById(
        "tradesBody"
    );

    if (trades.length === 0) {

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

            <td><strong>${escapeHTML(t.symbol)}</strong></td>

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

    document.getElementById(
        "lastUpdate"
    ).textContent = formatTime(
        data.updated_at
    );

    document.getElementById(
        "lastScan"
    ).textContent = formatTime(
        data.last_scan
    );

    document.getElementById(
        "maxPositions"
    ).textContent =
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

        document.getElementById(
            "botStatus"
        ).textContent = "DATA CONNECTION ERROR";

        document.getElementById(
            "statusDot"
        ).className = "dot offline";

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