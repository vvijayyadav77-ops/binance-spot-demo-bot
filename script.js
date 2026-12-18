/* =========================================================
   BINANCE CONSTITUTION PAPER BOT — DASHBOARD
   LONG ONLY | MOMENTUM | PAPER TRADING
   ========================================================= */

const CONFIG = {
    DATA_URL: "./data/trading_data.json",
    BINANCE_URL: "https://data-api.binance.vision",
    JSON_REFRESH_MS: 10000,
    PRICE_REFRESH_MS: 3000
};

let botData = {};
let livePrices = {};
let lastJSONUpdate = null;

const $ = id => document.getElementById(id);


/* =========================================================
   HELPERS
   ========================================================= */

function number(value, fallback = 0) {
    const n = Number(value);
    return Number.isFinite(n) ? n : fallback;
}

function firstValue(object, keys, fallback = undefined) {
    for (const key of keys) {
        if (object && object[key] !== undefined && object[key] !== null) {
            return object[key];
        }
    }
    return fallback;
}

function formatINR(value) {
    return "₹" + number(value).toLocaleString("en-IN", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2
    });
}

function formatUSDT(value) {
    return "$" + number(value).toFixed(6);
}

function formatPercent(value) {
    return number(value).toFixed(2) + "%";
}

function safeText(value, fallback = "—") {
    if (value === undefined || value === null || value === "") {
        return fallback;
    }
    return String(value);
}

function setText(id, value) {
    const element = $(id);
    if (element) element.textContent = value;
}

function setHTML(id, value) {
    const element = $(id);
    if (element) element.innerHTML = value;
}

function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#039;"
    })[char]);
}

function formatTime(value) {
    if (!value) return "—";

    const date = new Date(value);

    if (Number.isNaN(date.getTime())) {
        return safeText(value);
    }

    return date.toLocaleString("en-IN", {
        timeZone: "Asia/Kolkata",
        dateStyle: "medium",
        timeStyle: "medium"
    });
}

function getRate() {
    const market = botData.market || {};

    return number(firstValue(market, [
        "usdt_inr",
        "usd_inr",
        "inr_rate",
        "conversion_rate"
    ], firstValue(botData, [
        "usdt_inr",
        "usd_inr",
        "inr_rate"
    ], 0)));
}

function getSymbol(item) {
    return safeText(firstValue(item, [
        "symbol",
        "coin",
        "asset"
    ], ""));
}


/* =========================================================
   LOAD JSON DATA
   ========================================================= */

async function loadBotData() {
    try {
        const response = await fetch(
            CONFIG.DATA_URL + "?t=" + Date.now(),
            { cache: "no-store" }
        );

        if (!response.ok) {
            throw new Error("JSON HTTP " + response.status);
        }

        botData = await response.json();
        lastJSONUpdate = new Date();

        renderDashboard();

        setText(
            "livePriceStatus",
            "JSON CONNECTED"
        );

    } catch (error) {
        console.error("Dashboard JSON error:", error);

        setText("botStatus", "DATA CONNECTION ERROR");
        setText("livePriceStatus", "JSON CONNECTION FAILED");
    }
}


/* =========================================================
   DASHBOARD METRICS
   ========================================================= */

function renderMetrics() {
    const initial = number(botData.initial_balance_inr);
    const cash = number(botData.cash_inr);

    const realised = number(botData.realised_pnl_inr);
    const fees = number(botData.total_fees_inr);

    const positions = Array.isArray(botData.positions)
        ? botData.positions
        : [];

    const rate = getRate();

    let positionValue = 0;
    let unrealised = 0;

    positions.forEach(position => {
        const symbol = getSymbol(position);

        const entryPrice = number(firstValue(position, [
            "entry_price_usdt",
            "entry_price",
            "buy_price_usdt"
        ]));

        const quantity = number(firstValue(position, [
            "quantity",
            "qty",
            "remaining_quantity"
        ]));

        const currentPrice = getLivePrice(symbol, position);

        const entryValue = number(firstValue(position, [
            "invested_inr",
            "cost_inr",
            "entry_value_inr"
        ], entryPrice * quantity * rate));

        const currentValue = currentPrice > 0 && rate > 0
            ? currentPrice * quantity * rate
            : entryValue;

        positionValue += currentValue;

        unrealised += currentValue - entryValue;
    });

    const equity = cash + positionValue;

    setText("initial", formatINR(initial));
    setText("cash", formatINR(cash));
    setText("equity", formatINR(equity));
    setText("realised", formatINR(realised));
    setText("unrealised", formatINR(unrealised));
    setText("fees", formatINR(fees));
}


/* =========================================================
   BOT STATUS
   ========================================================= */

function renderStatus() {
    const status = safeText(
        botData.bot_status,
        "WAITING"
    ).toUpperCase();

    const session = botData.session || {};

    const sessionStatus = safeText(firstValue(session, [
        "status",
        "session_status"
    ], status));

    setText("botStatus", status);
    setText("sessionStatus", sessionStatus);

    const start = firstValue(session, [
        "start_time",
        "started_at",
        "start"
    ]);

    const end = firstValue(session, [
        "scheduled_end",
        "end_time",
        "end"
    ]);

    setText("sessionStart", formatTime(start));
    setText("sessionEnd", formatTime(end));

    setText(
        "lastUpdate",
        formatTime(botData.last_update)
    );
}


/* =========================================================
   MARKET & INR CONVERSION
   ========================================================= */

function renderMarket() {
    const market = botData.market || {};

    const rate = getRate();

    const btcStatus = firstValue(market, [
        "btc_status",
        "btc_market",
        "btc_trend"
    ], "—");

    const rateSource = firstValue(market, [
        "rate_source",
        "conversion_source",
        "inr_source"
    ], "—");

    const rateTime = firstValue(market, [
        "rate_updated_at",
        "rate_time",
        "conversion_updated_at"
    ]);

    const buyRate = firstValue(market, [
        "buy_rate",
        "usdt_inr_buy"
    ], rate);

    const sellRate = firstValue(market, [
        "sell_rate",
        "usdt_inr_sell"
    ], rate);

    setText("btc", safeText(btcStatus));
    setText("rate", rate > 0 ? formatINR(rate) : "Unavailable");

    setText(
        "buyRate",
        number(buyRate) > 0 ? formatINR(buyRate) : "—"
    );

    setText(
        "sellRate",
        number(sellRate) > 0 ? formatINR(sellRate) : "—"
    );

    setText("rateSource", safeText(rateSource));
    setText("rateTime", formatTime(rateTime));

    setText(
        "scanCount",
        safeText(firstValue(market, [
            "scanned_coins",
            "scan_count",
            "coins_scanned"
        ], 0))
    );

    setText(
        "buySignals",
        safeText(firstValue(market, [
            "buy_signals",
            "buy_signal_count"
        ], 0))
    );
}


/* =========================================================
   LIVE BINANCE PRICE
   ========================================================= */

function getLivePrice(symbol, position = {}) {
    if (!symbol) return 0;

    const live = number(livePrices[symbol]);

    if (live > 0) return live;

    const market = botData.market || {};
    const stored = market.live_prices_usdt || {};

    if (number(stored[symbol]) > 0) {
        return number(stored[symbol]);
    }

    return number(firstValue(position, [
        "current_price_usdt",
        "current_price",
        "entry_price_usdt",
        "entry_price"
    ]));
}

async function refreshLivePrices() {
    try {
        const symbols = new Set();

        const watchlist = Array.isArray(botData.watchlist)
            ? botData.watchlist
            : [];

        const positions = Array.isArray(botData.positions)
            ? botData.positions
            : [];

        watchlist.forEach(item => {
            const symbol = getSymbol(item);
            if (symbol) symbols.add(symbol);
        });

        positions.forEach(item => {
            const symbol = getSymbol(item);
            if (symbol) symbols.add(symbol);
        });

        symbols.add("BTCUSDT");

        if (symbols.size === 0) return;

        const response = await fetch(
            CONFIG.BINANCE_URL + "/api/v3/ticker/price",
            { cache: "no-store" }
        );

        if (!response.ok) {
            throw new Error("Binance HTTP " + response.status);
        }

        const allPrices = await response.json();

        const needed = new Set(symbols);

        allPrices.forEach(item => {
            if (needed.has(item.symbol)) {
                livePrices[item.symbol] = number(item.price);
            }
        });

        renderDashboard();

        setText("livePriceStatus", "BINANCE LIVE PRICE CONNECTED");

        setText(
            "livePriceTime",
            new Date().toLocaleTimeString("en-IN", {
                timeZone: "Asia/Kolkata"
            })
        );

    } catch (error) {
        console.error("Binance live price error:", error);
        setText("livePriceStatus", "BINANCE PRICE CONNECTION ERROR");
    }
}


/* =========================================================
   OPEN POSITION
   ========================================================= */

function renderPosition() {
    const positions = Array.isArray(botData.positions)
        ? botData.positions
        : [];

    if (positions.length === 0) {
        setHTML("position", "<p>No open position</p>");
        return;
    }

    const rate = getRate();

    const html = positions.map(position => {
        const symbol = getSymbol(position);

        const entry = number(firstValue(position, [
            "entry_price_usdt",
            "entry_price"
        ]));

        const current = getLivePrice(symbol, position);

        const quantity = number(firstValue(position, [
            "quantity",
            "qty",
            "remaining_quantity"
        ]));

        const target = number(firstValue(position, [
            "target_price_usdt",
            "target_price"
        ]));

        const stop = number(firstValue(position, [
            "stop_loss_price_usdt",
            "stop_loss_price"
        ]));

        const entryINR = entry * rate;
        const currentINR = current * rate;

        const pnl = (current - entry) * quantity * rate;

        const pnlClass = pnl >= 0 ? "positive" : "negative";

        return `
          <div class="position-card">
            <h3>${escapeHTML(symbol)}</h3>

            <div class="grid info">
              <div>
                <label>Entry Price</label>
                <b>${formatUSDT(entry)}</b>
              </div>

              <div>
                <label>Current Price</label>
                <b>${formatUSDT(current)}</b>
              </div>

              <div>
                <label>Entry INR Reference</label>
                <b>${formatINR(entryINR)}</b>
              </div>

              <div>
                <label>Current INR Reference</label>
                <b>${formatINR(currentINR)}</b>
              </div>

              <div>
                <label>Quantity</label>
                <b>${quantity.toFixed(8)}</b>
              </div>

              <div>
                <label>Target</label>
                <b>${formatUSDT(target)}</b>
              </div>

              <div>
                <label>Stop Loss</label>
                <b>${formatUSDT(stop)}</b>
              </div>

              <div>
                <label>Unrealised P&amp;L</label>
                <b class="${pnlClass}">${formatINR(pnl)}</b>
              </div>
            </div>
          </div>
        `;
    }).join("");

    setHTML("position", html);
}


/* =========================================================
   WATCHLIST
   ========================================================= */

function renderWatchlist() {
    const watchlist = Array.isArray(botData.watchlist)
        ? botData.watchlist
        : [];

    if (watchlist.length === 0) {
        setHTML(
            "watchRows",
            '<tr><td colspan="9">Waiting for watchlist data…</td></tr>'
        );
        return;
    }

    const rate = getRate();

    const html = watchlist.map(item => {
        const symbol = getSymbol(item);

        const price = getLivePrice(symbol, item);

        const inrPrice = price * rate;

        const change = number(firstValue(item, [
            "price_change_percent",
            "change_24h",
            "priceChangePercent",
            "change_percent"
        ]));

        const rsi = number(item.rsi);

        const ema9 = number(firstValue(item, [
            "ema9",
            "ema_9"
        ]));

        const ema21 = number(firstValue(item, [
            "ema21",
            "ema_21"
        ]));

        const macd = firstValue(item, [
            "macd",
            "macd_status",
            "macd_signal"
        ], "—");

        const volume = firstValue(item, [
            "volume_confirmed",
            "volume",
            "volume_status"
        ], "—");

        const signal = firstValue(item, [
            "signal",
            "buy_status",
            "entry_status",
            "status"
        ], "WATCH");

        const passed = (
            signal === true ||
            String(signal).toUpperCase().includes("BUY PASS") ||
            String(signal).toUpperCase() === "BUY"
        );

        const signalClass = passed ? "positive" : "negative";

        let macdText = macd;

        if (typeof macd === "boolean") {
            macdText = macd ? "BULLISH" : "BEARISH";
        }

        let volumeText = volume;

        if (typeof volume === "boolean") {
            volumeText = volume ? "PASS" : "FAIL";
        }

        return `
          <tr>
            <td>${escapeHTML(symbol)}</td>

            <td>${formatUSDT(price)}</td>

            <td>${rate > 0 ? formatINR(inrPrice) : "—"}</td>

            <td class="${change >= 0 ? "positive" : "negative"}">
              ${formatPercent(change)}
            </td>

            <td>${rsi.toFixed(2)}</td>

            <td>
              ${ema9.toFixed(6)} / ${ema21.toFixed(6)}
            </td>

            <td>${escapeHTML(macdText)}</td>

            <td>${escapeHTML(volumeText)}</td>

            <td class="${signalClass}">
              ${escapeHTML(passed ? "BUY PASS" : signal)}
            </td>
          </tr>
        `;
    }).join("");

    setHTML("watchRows", html);
}


/* =========================================================
   RECENT PAPER TRADES
   ========================================================= */

function renderTrades() {
    const trades = Array.isArray(botData.trades)
        ? botData.trades
        : [];

    if (trades.length === 0) {
        setHTML(
            "tradeRows",
            '<tr><td colspan="9">No trades yet</td></tr>'
        );
        return;
    }

    const rate = getRate();

    const recentTrades = [...trades].reverse().slice(0, 30);

    const html = recentTrades.map(trade => {
        const symbol = getSymbol(trade);

        const side = safeText(trade.side, "—").toUpperCase();

        const quantity = number(firstValue(trade, [
            "quantity",
            "qty"
        ]));

        const price = number(firstValue(trade, [
            "price_usdt",
            "price",
            "execution_price"
        ]));

        const tradeRate = number(firstValue(trade, [
            "usdt_inr_rate",
            "inr_rate",
            "conversion_rate"
        ], rate));

        const fee = number(firstValue(trade, [
            "fee_inr",
            "fee",
            "fees"
        ]));

        const pnl = number(firstValue(trade, [
            "realised_pnl_inr",
            "realized_pnl_inr",
            "pnl_inr"
        ]));

        const reason = safeText(firstValue(trade, [
            "reason",
            "exit_reason",
            "entry_reason"
        ]));

        const time = firstValue(trade, [
            "time",
            "timestamp",
            "created_at"
        ]);

        return `
          <tr>
            <td>${formatTime(time)}</td>

            <td>${escapeHTML(side)}</td>

            <td>${escapeHTML(symbol)}</td>

            <td>${quantity.toFixed(8)}</td>

            <td>${formatUSDT(price)}</td>

            <td>${tradeRate > 0
                ? formatINR(price * tradeRate)
                : "—"}</td>

            <td>${formatINR(fee)}</td>

            <td class="${pnl >= 0 ? "positive" : "negative"}">
              ${formatINR(pnl)}
            </td>

            <td>${escapeHTML(reason)}</td>
          </tr>
        `;
    }).join("");

    setHTML("tradeRows", html);
}


/* =========================================================
   RENDER ALL
   ========================================================= */

function renderDashboard() {
    renderStatus();
    renderMetrics();
    renderMarket();
    renderPosition();
    renderWatchlist();
    renderTrades();
}


/* =========================================================
   START DASHBOARD
   ========================================================= */

async function startDashboard() {
    await loadBotData();

    await refreshLivePrices();

    setInterval(loadBotData, CONFIG.JSON_REFRESH_MS);

    setInterval(refreshLivePrices, CONFIG.PRICE_REFRESH_MS);
}

document.addEventListener("DOMContentLoaded", startDashboard);