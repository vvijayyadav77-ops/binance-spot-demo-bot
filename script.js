// =====================================
// CONFIGURATION
// =====================================

const DATA_URL = "./data/trading_data.json";
const REFRESH_INTERVAL = 1000;

function el(id) {
    return document.getElementById(id);
}

function num(v) {
    const n = Number(v);
    return Number.isFinite(n) ? n : 0;
}

function money(v) {
    return "₹" + num(v).toLocaleString("en-IN", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2
    });
}

function fixed(v) {
    return num(v).toFixed(2);
}

function escapeHTML(v) {
    return String(v ?? "").replace(/[&<>"']/g, function (c) {
        return {
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#39;"
        }[c];
    });
}

function formatTime(v) {
    if (!v) return "--";

    const d = new Date(v);

    return isNaN(d.getTime())
        ? String(v)
        : d.toLocaleString("en-IN");
}

function setText(id, value) {
    const node = el(id);
    if (node) node.textContent = value;
}

function setPNL(id, value) {
    const node = el(id);
    if (!node) return;

    const n = num(value);

    node.textContent = money(n);

    node.classList.toggle("positive", n >= 0);
    node.classList.toggle("negative", n < 0);
}

function duration(seconds) {
    const s = Math.max(0, Math.floor(num(seconds)));

    const m = Math.floor(s / 60);
    const r = s % 60;

    return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")} / 30:00`;
}


// =====================================
// BOT STATUS
// =====================================

function updateStatus(d) {

    const status = d.bot_status || "UNKNOWN";

    setText("botStatus", status);

    const dot = el("statusDot");

    if (dot) {
        dot.className =
            "dot " + (status === "RUNNING" ? "online" : "offline");
    }

    setText("sessionStatus", d.session_status || "--");
    setText("botError", d.error || "None");
}


// =====================================
// ACCOUNT
// =====================================

function updateAccount(d) {

    const a = d.account || {};
    const c = d.config || {};

    setText(
        "startingCapital",
        money(c.initial_balance_inr || d.initial_balance || 10000)
    );

    setText("equity", money(a.equity_inr));
    setText("cash", money(a.cash_inr));

    setPNL("totalPnl", a.total_pnl_inr);
    setPNL("realisedPnl", a.realised_pnl_inr);
    setPNL("unrealisedPnl", a.unrealised_pnl_inr);

    setText("fees", money(a.total_fees_inr));
}


// =====================================
// TRADING RULES
// =====================================

function updateRules(d) {

    const c = d.config || {};
    const m = d.market || {};

    setText("maxPositions", c.max_open_positions ?? 1);

    const btcTrend =
        m.btc_trend || d.btc_trend || "DATA UNAVAILABLE";

    setText("btcTrend", btcTrend);

    const btc = el("btcTrend");

    if (btc) {
        btc.classList.remove("positive", "negative");

        if (btcTrend === "BEARISH") {
            btc.classList.add("negative");
        }

        if (btcTrend === "BULLISH") {
            btc.classList.add("positive");
        }
    }

    const shield = el("shieldStatus");

    if (shield) {
        const active = Boolean(c.profit_shield);

        shield.textContent = active ? "ACTIVE" : "INACTIVE";

        shield.className =
            "badge " + (active ? "green" : "red");
    }

    const entryStatus = el("entryStatus");

    if (entryStatus) {
        entryStatus.textContent = "ENABLED";
        entryStatus.className = "badge green";
    }
}


// =====================================
// OPEN POSITIONS
// =====================================

function updatePositions(d) {

    const list = Array.isArray(d.positions) ? d.positions : [];

    setText("positionCount", `${list.length} / 1`);

    const body = el("positionsBody");

    if (!body) return;

    if (!list.length) {
        body.innerHTML =
            '<tr><td colspan="10">No Open Position</td></tr>';
        return;
    }

    body.innerHTML = list.slice(0, 1).map(p => {

        const pnl = num(p.unrealised_pnl_inr);
        const loss = num(p.loss_duration_seconds);

        return `
            <tr>
                <td><strong>${escapeHTML(p.symbol)}</strong></td>

                <td>${escapeHTML(p.strategy || "MOMENTUM")}</td>

                <td>${money(p.entry_price_inr)}</td>

                <td>${money(p.current_price_inr)}</td>

                <td>${money(p.target_price_inr)}</td>

                <td>${money(p.stop_loss_price_inr)}</td>

                <td>
                    ${num(p.trailing_stop_inr) > 0
                        ? money(p.trailing_stop_inr)
                        : "--"}
                </td>

                <td>
                    ${num(p.locked_profit_pct) > 0
                        ? fixed(p.locked_profit_pct) + "%"
                        : "Not locked"}
                </td>

                <td class="${pnl >= 0 ? "positive" : "negative"}">
                    ${money(pnl)}
                </td>

                <td class="${loss > 0 ? "negative" : "positive"}">
                    ${loss > 0 ? duration(loss) : "00:00 / 30:00"}
                </td>
            </tr>
        `;

    }).join("");
}


// =====================================
// MOMENTUM STRATEGY
// =====================================

function updateStrategy(d) {

    const s = (d.strategy_stats || {}).momentum || {};

    setText("momentumTrades", s.trades || 0);

    setPNL("momentumPnl", s.realised_pnl_inr);
}


// =====================================
// MARKET WATCHLIST
// =====================================

function updateWatchlist(d) {

    const coins = Array.isArray(d.market_watchlist)
        ? d.market_watchlist
        : (Array.isArray(d.watchlist) ? d.watchlist : []);

    const bullish = coins
        .filter(x => String(x.trend || "").toUpperCase().includes("BULL"))
        .slice(0, 5);

    const bearish = coins
        .filter(x => String(x.trend || "").toUpperCase().includes("BEAR"))
        .slice(0, 5);

    function render(arr, bodyId, label, cls) {

        const body = el(bodyId);

        if (!body) return;

        if (!arr.length) {
            body.innerHTML =
                `<tr><td colspan="3">No ${label} Coins</td></tr>`;
            return;
        }

        body.innerHTML = arr.map(x => `
            <tr>
                <td><strong>${escapeHTML(x.symbol)}</strong></td>

                <td>${money(x.price_inr || x.price)}</td>

                <td class="${cls}">${label}</td>
            </tr>
        `).join("");
    }

    render(bullish, "bullishCoinsBody", "BULLISH", "positive");

    render(bearish, "bearishCoinsBody", "BEARISH", "negative");
}


// =====================================
// RECENT TRADES
// =====================================

function updateTrades(d) {

    const body = el("tradesBody");

    if (!body) return;

    const trades = Array.isArray(d.trades) ? [...d.trades] : [];

    trades.reverse();

    const recent = trades.slice(0, 30);

    if (!recent.length) {
        body.innerHTML =
            '<tr><td colspan="8">No Trades Yet</td></tr>';
        return;
    }

    body.innerHTML = recent.map(t => {

        const pnl = num(t.net_pnl_inr);

        return `
            <tr>
                <td>${formatTime(t.time)}</td>

                <td><strong>${escapeHTML(t.symbol)}</strong></td>

                <td>${escapeHTML(t.strategy || "MOMENTUM")}</td>

                <td>${escapeHTML(t.side || "LONG")}</td>

                <td>${money(t.entry_price_inr)}</td>

                <td>${money(t.exit_price_inr)}</td>

                <td class="${pnl >= 0 ? "positive" : "negative"}">
                    ${money(pnl)}
                </td>

                <td>${escapeHTML(t.reason || "--")}</td>
            </tr>
        `;

    }).join("");
}


// =====================================
// BOT INFORMATION
// =====================================

function updateInfo(d) {

    setText("lastUpdate", formatTime(d.updated_at));

    setText("lastScan", formatTime(d.last_scan));

    const t = d.updated_at
        ? new Date(d.updated_at).getTime()
        : 0;

    const age = t
        ? Math.max(0, Math.floor((Date.now() - t) / 1000))
        : null;

    setText(
        "marketFreshness",
        age === null
            ? "No data"
            : age <= 10
                ? `JSON updated ${age}s ago`
                : `STALE: ${age}s old`
    );
}


// =====================================
// RENDER DASHBOARD
// =====================================

function renderDashboard(d) {

    updateStatus(d);

    updateAccount(d);

    updateRules(d);

    updatePositions(d);

    updateStrategy(d);

    updateWatchlist(d);

    updateTrades(d);

    updateInfo(d);
}


// =====================================
// LOAD JSON DATA
// =====================================

async function loadDashboard() {

    try {

        const response = await fetch(
            DATA_URL + "?t=" + Date.now(),
            { cache: "no-store" }
        );

        if (!response.ok) {
            throw new Error("HTTP " + response.status);
        }

        const data = await response.json();

        renderDashboard(data);

    } catch (err) {

        console.error("Dashboard fetch error:", err);

        setText("botStatus", "DATA CONNECTION ERROR");

        setText("botError", err.message || "Connection Error");

        setText("marketFreshness", "Connection error");

        const dot = el("statusDot");

        if (dot) {
            dot.className = "dot offline";
        }
    }
}


// =====================================
// START DASHBOARD
// =====================================

loadDashboard();

setInterval(loadDashboard, REFRESH_INTERVAL);