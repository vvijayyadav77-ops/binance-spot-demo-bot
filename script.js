/* =========================================================
   BINANCE CONSTITUTION PAPER BOT — DASHBOARD
   LONG ONLY | MOMENTUM | PAPER TRADING
   DISPLAY CURRENCY: INR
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
        if (
            object &&
            object[key] !== undefined &&
            object[key] !== null
        ) {
            return object[key];
        }
    }
    return fallback;
}

function formatINR(value) {
    if (value === null || value === undefined ||
        !Number.isFinite(Number(value))) {
        return "—";
    }

    return "₹" + Number(value).toLocaleString("en-IN", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2
    });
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


/* =========================================================
   INR CONVERSION
   BOT FORMAT: market.usdt_inr.mid
   ========================================================= */

function getConversion() {
    return botData.market?.usdt_inr || {};
}

function getRate() {
    const conversion = getConversion();

    return number(firstValue(conversion, [
        "mid",
        "buy",
        "sell",
        "usdt_inr",
        "usd_inr"
    ], 0));
}

function getBuyRate() {
    const conversion = getConversion();
    return number(conversion.buy, getRate());
}

function getSellRate() {
    const conversion = getConversion();
    return number(conversion.sell, getRate());
}

function getSymbol(item) {
    return safeText(firstValue(item, [
        "symbol",
        "coin",
        "asset"
    ], ""));
}

function usdtToINR(price, rate = getRate()) {
    if (price <= 0 || rate <= 0) return null;
    return price * rate;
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

        const data = await response.json();

        if (!data || typeof data !== "object") {
            throw new Error("INVALID JSON DATA");
        }

        botData = data;
        lastJSONUpdate = new Date();

        renderDashboard();

        setText("jsonConnectionStatus", "JSON CONNECTED");

    } catch (error) {
        console.error("Dashboard JSON error:", error);

        setText("botStatus", "DATA CONNECTION ERROR");
        setText("jsonConnectionStatus", "JSON CONNECTION FAILED");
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

    const market = botData.market || {};
    const equityData = market.equity || {};

    const rate = getRate();

    const positions = Array.isArray(botData.positions)
        ? botData.positions
        : [];

    let positionValue = 0;
    let fallbackUnrealised = 0;

    positions.forEach(position => {
        const symbol = getSymbol(position);
        const quantity = number(position.quantity);

        const currentPrice = getLivePrice(symbol, position);

        if (currentPrice > 0 && rate > 0) {
            const value = currentPrice * quantity * rate;
            positionValue += value;

            const entryCost =
                quantity * number(position.entry_price_inr);

            const originalQty = Math.max(
                number(position.original_quantity),
                0.000000000001
            );

            const entryFeeShare =
                number(position.entry_fee_inr) *
                quantity / originalQty;

            const estimatedExitFee = value * 0.001;

            fallbackUnrealised +=
                value -
                estimatedExitFee -
                entryCost -
                entryFeeShare;
        }
    });

    const equity = number(
        equityData.equity_inr,
        cash + positionValue
    );

    const unrealised = number(
        equityData.unrealised_pnl_inr,
        fallbackUnrealised
    );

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

    const sessionStatus = safeText(
        session.status,
        status
    );

    setText("botStatus", status);
    setText("sessionStatus", sessionStatus);

    setText(
        "sessionStart",
        formatTime(session.start_ist || session.start_utc)
    );

    setText(
        "sessionEnd",
        formatTime(session.end_ist || session.end_utc)
    );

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
    const conversion = getConversion();

    const rate = getRate();

    const btcStatus = firstValue(market, [
        "btc_market",
        "btc_status",
        "btc_trend"
    ], "—");

    const rateSource = firstValue(market, [
        "inr_conversion_source"
    ], conversion.source || "—");

    const rateTime = firstValue(conversion, [
        "fetched_at_ist",
        "fetched_at"
    ]);

    setText("btc", safeText(btcStatus));

    setText(
        "rate",
        rate > 0 ? formatINR(rate) : "Unavailable"
    );

    setText(
        "buyRate",
        getBuyRate() > 0 ? formatINR(getBuyRate()) : "—"
    );

    setText(
        "sellRate",
        getSellRate() > 0 ? formatINR(getSellRate()) : "—"
    );

    setText("rateSource", safeText(rateSource));

    setText("rateTime", formatTime(rateTime));

    setText(
        "scanCount",
        safeText(market.scan_count, "0")
    );

    setText(
        "buySignals",
        safeText(market.buy_signal_count, "0")
    );
}


/* =========================================================
   LIVE BINANCE PRICE
   ========================================================= */

function getLivePrice(symbol, item = {}) {
    if (!symbol) return 0;

    const live = number(livePrices[symbol]);

    if (live > 0) return live;

    const stored = botData.market?.live_prices_usdt || {};

    if (number(stored[symbol]) > 0) {
        return number(stored[symbol]);
    }

    return number(firstValue(item, [
        "price_quote",
        "current_price_usdt",
        "entry_price_usdt"
    ], 0));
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

        const symbolArray = [...symbols];

        if (!symbolArray.length) return;

        const query = encodeURIComponent(
            JSON.stringify(symbolArray)
        );

        const url =
            CONFIG.BINANCE_URL +
            "/api/v3/ticker/price?symbols=" +
            query;

        const response = await fetch(url, {
            cache: "no-store"
        });

        if (!response.ok) {
            throw new Error("Binance HTTP " + response.status);
        }

        const prices = await response.json();

        if (!Array.isArray(prices)) {
            throw new Error("INVALID BINANCE PRICE RESPONSE");
        }

        prices.forEach(item => {
            const price = number(item.price);

            if (item.symbol && price > 0) {
                livePrices[item.symbol] = price;
            }
        });

        renderDashboard();

        setText(
            "livePriceStatus",
            "BINANCE LIVE PRICE CONNECTED"
        );

        setText(
            "livePriceTime",
            new Date().toLocaleTimeString("en-IN", {
                timeZone: "Asia/Kolkata"
            })
        );

    } catch (error) {
        console.error("Binance live price error:", error);

        setText(
            "livePriceStatus",
            "BINANCE PRICE CONNECTION ERROR"
        );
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

        const entry = number(position.entry_price_usdt);

        const current = getLivePrice(symbol, position);

        const quantity = number(position.quantity);

        const entryINR = usdtToINR(entry, rate);

        const currentINR = usdtToINR(current, rate);

        // Actual strategy levels
        const targetINR = usdtToINR(entry * 1.03, rate);

        const stop50INR = usdtToINR(entry * 0.995, rate);

        const stop75INR = usdtToINR(entry * 0.9925, rate);

        const finalStopINR = usdtToINR(entry * 0.99, rate);

        const trailing = number(
            position.trailing_stop_usdt
        );

        const trailingINR = trailing > 0
            ? usdtToINR(trailing, rate)
            : null;

        const originalQty = Math.max(
            number(position.original_quantity),
            0.000000000001
        );

        const entryCost =
            quantity * number(position.entry_price_inr);

        const entryFeeShare =
            number(position.entry_fee_inr) *
            quantity / originalQty;

        const currentValue = currentINR !== null
            ? currentINR * quantity
            : null;

        const exitFee = currentValue !== null
            ? currentValue * 0.001
            : 0;

        const pnl = currentValue !== null
            ? currentValue - exitFee - entryCost - entryFeeShare
            : null;

        const pnlClass =
            pnl === null ? "" :
            pnl >= 0 ? "positive" : "negative";

        const trailingStatus = position.trailing_active
            ? "ACTIVE"
            : "NOT ACTIVE";

        return `
          <div class="position-card">

            <h3>${escapeHTML(symbol)}</h3>

            <div class="grid info">

              <div>
                <label>Entry Price</label>
                <b>${formatINR(entryINR)}</b>
              </div>

              <div>
                <label>Current Price</label>
                <b>${formatINR(currentINR)}</b>
              </div>

              <div>
                <label>Entry Price (USDT Reference)</label>
                <b>${entry.toFixed(6)} USDT</b>
              </div>

              <div>
                <label>Current Price (USDT Reference)</label>
                <b>${current.toFixed(6)} USDT</b>
              </div>

              <div>
                <label>Quantity</label>
                <b>${quantity.toFixed(8)}</b>
              </div>

              <div>
                <label>Take Profit (+3%)</label>
                <b>${formatINR(targetINR)}</b>
              </div>

              <div>
                <label>Stop Loss Stage 1 (-0.50%)</label>
                <b>${formatINR(stop50INR)}</b>
                <small>${position.stop_50_done ? "EXECUTED" : "SELL 50%"}</small>
              </div>

              <div>
                <label>Stop Loss Stage 2 (-0.75%)</label>
                <b>${formatINR(stop75INR)}</b>
                <small>${position.stop_75_done ? "EXECUTED" : "SELL 50% REMAINING"}</small>
              </div>

              <div>
                <label>Final Stop Loss (-1.00%)</label>
                <b>${formatINR(finalStopINR)}</b>
                <small>EXIT REMAINING QUANTITY</small>
              </div>

              <div>
                <label>Trailing Stop</label>
                <b>${formatINR(trailingINR)}</b>
                <small>${trailingStatus}</small>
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

        const inrPrice = usdtToINR(price, rate);

        const change = number(item.change_24h_pct);

        const rsi = item.rsi === null
            ? null
            : number(item.rsi);

        const ema9 = number(item.ema9);
        const ema21 = number(item.ema21);

        const checks = item.checks || {};

        const macdPassed = Boolean(
            checks.macd_histogram_positive
        );

        const volumePassed = Boolean(
            checks.volume_confirmation
        );

        const eligible = Boolean(item.eligible);

        const btcBearish = Boolean(
            item.btc_market_bearish
        );

        let signalText = "WATCH";

        let passed = false;

        if (btcBearish && eligible) {
            signalText = "BUY BLOCKED - BTC BEARISH";
        } else if (eligible) {
            signalText = "BUY PASS";
            passed = true;
        } else {
            signalText = safeText(
                item.reason,
                "ENTRY RULES NOT MET"
            );
        }

        const signalClass = passed
            ? "positive"
            : "negative";

        return `
          <tr>

            <td>${escapeHTML(symbol)}</td>

            <td>${formatINR(inrPrice)}</td>

            <td>${formatPercent(change)}</td>

            <td>${rsi === null ? "—" : rsi.toFixed(2)}</td>

            <td>
              ${ema9.toFixed(6)} / ${ema21.toFixed(6)}
            </td>

            <td class="${macdPassed ? "positive" : "negative"}">
              ${macdPassed ? "BULLISH" : "NOT PASSED"}
            </td>

            <td class="${volumePassed ? "positive" : "negative"}">
              ${volumePassed ? "PASS" : "FAIL"}
            </td>

            <td>${formatINR(inrPrice)}</td>

            <td class="${signalClass}">
              ${escapeHTML(signalText)}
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

        const side = safeText(
            trade.side,
            "—"
        ).toUpperCase();

        const quantity = number(trade.quantity);

        const price = number(trade.price_quote);

        const tradeRate = number(
            trade.usdt_inr_reference,
            rate
        );

        const priceINR = usdtToINR(price, tradeRate);

        const fee = number(trade.fee_inr);

        const pnl = number(trade.realised_pnl_inr);

        const reason = safeText(trade.reason);

        const time = trade.time_ist || trade.time;

        return `
          <tr>

            <td>${formatTime(time)}</td>

            <td>${escapeHTML(side)}</td>

            <td>${escapeHTML(symbol)}</td>

            <td>${quantity.toFixed(8)}</td>

            <td>${formatINR(priceINR)}</td>

            <td>${formatINR(trade.gross_inr)}</td>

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

document.addEventListener(
    "DOMContentLoaded",
    startDashboard
);