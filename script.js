/* ============================================================
   BINANCE SPOT LONG-ONLY PAPER BOT
   LIVE DASHBOARD
   Binance Live Prices + Paper Trading JSON
   ============================================================ */

const DATA_URL = "data/trading_data.json";

const BINANCE_URL =
    "https://data-api.binance.vision/api/v3/ticker/price";

const INR = new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 2
});

const NUM = (v, d = 4) =>
    v !== null &&
    v !== undefined &&
    Number.isFinite(Number(v))
        ? Number(v).toLocaleString("en-IN", {
            maximumFractionDigits: d
        })
        : "—";

const pct = v =>
    v !== null &&
    v !== undefined &&
    Number.isFinite(Number(v))
        ? `${Number(v).toFixed(2)}%`
        : "—";


/* ============================================================
   GLOBAL STATE
   ============================================================ */

let dashboardData = null;

let livePrices = {};

let lastPriceUpdate = null;

let priceUpdating = false;

let dataUpdating = false;


/* ============================================================
   HELPERS
   ============================================================ */

function set(id, value) {

    const element = document.getElementById(id);

    if (element) {

        element.textContent = value ?? "—";
    }
}


function time(value) {

    if (!value) return "—";

    try {

        return new Date(value).toLocaleString(
            "en-IN",
            {
                timeZone: "Asia/Kolkata"
            }
        );

    } catch {

        return value;
    }
}


function quality(signal) {

    return signal.eligible
        ? '<span class="good">BUY PASS</span>'
        : '<span class="warn">NO BUY</span>';
}


function getRate() {

    const fx = dashboardData?.market?.usdt_inr;

    const rate = Number(fx?.mid);

    return (
        fx?.available &&
        Number.isFinite(rate) &&
        rate > 0
    )
        ? rate
        : null;
}


function getLivePrice(symbol, fallback = null) {

    const live = Number(livePrices[symbol]);

    if (
        Number.isFinite(live) &&
        live > 0
    ) {

        return live;
    }

    const old = Number(fallback);

    return (
        Number.isFinite(old) &&
        old > 0
    )
        ? old
        : null;
}


/* ============================================================
   BINANCE LIVE PRICE FETCH
   ============================================================ */

async function refreshLivePrices() {

    if (priceUpdating) return;

    if (!dashboardData) return;

    priceUpdating = true;

    try {

        const symbols = new Set();

        // Watchlist coins

        for (
            const coin of dashboardData.watchlist || []
        ) {

            if (coin.symbol) {

                symbols.add(coin.symbol);
            }
        }

        // Open position

        for (
            const position of dashboardData.positions || []
        ) {

            if (position.symbol) {

                symbols.add(position.symbol);
            }
        }

        // BTC market reference

        symbols.add("BTCUSDT");

        if (symbols.size === 0) return;

        const query = encodeURIComponent(
            JSON.stringify([...symbols])
        );

        const url =
            `${BINANCE_URL}?symbols=${query}`;

        const response = await fetch(
            url,
            {
                cache: "no-store"
            }
        );

        if (!response.ok) {

            throw new Error(
                `BINANCE HTTP ${response.status}`
            );
        }

        const result = await response.json();

        if (!Array.isArray(result)) {

            throw new Error(
                "INVALID BINANCE RESPONSE"
            );
        }

        const updated = {};

        for (const item of result) {

            const price = Number(item.price);

            if (
                item.symbol &&
                Number.isFinite(price) &&
                price > 0
            ) {

                updated[item.symbol] = price;
            }
        }

        livePrices = {
            ...livePrices,
            ...updated
        };

        lastPriceUpdate = new Date();

        renderDashboard();

        set(
            "livePriceStatus",
            "BINANCE LIVE"
        );

        set(
            "livePriceTime",
            lastPriceUpdate.toLocaleTimeString(
                "en-IN",
                {
                    timeZone: "Asia/Kolkata"
                }
            )
        );

    } catch (error) {

        console.error(
            "LIVE PRICE ERROR:",
            error
        );

        set(
            "livePriceStatus",
            "LIVE PRICE CONNECTION ERROR"
        );

    } finally {

        priceUpdating = false;
    }
}


/* ============================================================
   POSITION
   ============================================================ */

function renderPosition(positions, market) {

    const box = document.getElementById("position");

    if (!box) return;

    if (!positions?.length) {

        box.innerHTML =
            '<p class="empty">No open position</p>';

        return;
    }

    const p = positions[0];

    const rate = getRate();

    const live = getLivePrice(
        p.symbol,
        market?.live_prices_usdt?.[p.symbol]
    );

    const quantity = Number(p.quantity || 0);

    const entryUSDT = Number(
        p.entry_price_usdt || 0
    );

    const entryINR = Number(
        p.entry_price_inr || 0
    );

    const liveINR =
        live && rate
            ? live * rate
            : null;

    const gain =
        live && entryUSDT > 0
            ? (live / entryUSDT - 1) * 100
            : null;

    const currentValue =
        liveINR !== null
            ? quantity * liveINR
            : null;

    const highestUSDT = Number(
        p.highest_price_usdt || entryUSDT
    );

    const highestINR =
        highestUSDT > 0 && rate
            ? highestUSDT * rate
            : null;

    const trailingUSDT = Number(
        p.trailing_stop_usdt || 0
    );

    const trailingINR =
        trailingUSDT > 0 && rate
            ? trailingUSDT * rate
            : null;

    const gainClass =
        gain === null
            ? ""
            : gain >= 0
                ? "good"
                : "bad";

    box.innerHTML = `

        <div class="grid info">

            <div>
                <label>Symbol</label>
                <b>${p.symbol}</b>
            </div>

            <div>
                <label>Quantity Remaining</label>
                <b>${NUM(quantity, 8)}</b>
            </div>

            <div>
                <label>Entry Price (INR Reference)</label>
                <b>
                    ${entryINR > 0
                        ? INR.format(entryINR)
                        : "—"}
                </b>
            </div>

            <div>
                <label>Live Price (USDT)</label>
                <b>
                    ${live !== null
                        ? NUM(live, 8)
                        : "Unavailable"}
                </b>
            </div>

            <div>
                <label>Current Price (INR Reference)</label>
                <b>
                    ${liveINR !== null
                        ? INR.format(liveINR)
                        : "Unavailable"}
                </b>
            </div>

            <div>
                <label>Current Position Value</label>
                <b>
                    ${currentValue !== null
                        ? INR.format(currentValue)
                        : "Unavailable"}
                </b>
            </div>

            <div>
                <label>Unrealised Move</label>
                <b class="${gainClass}">
                    ${pct(gain)}
                </b>
            </div>

            <div>
                <label>Highest Price</label>
                <b>
                    ${highestINR !== null
                        ? INR.format(highestINR)
                        : "—"}
                </b>
            </div>

            <div>
                <label>Trailing Stop</label>
                <b>
                    ${trailingINR !== null
                        ? INR.format(trailingINR)
                        : "Not active"}
                </b>
            </div>

            <div>
                <label>Trailing Status</label>
                <b>
                    ${p.trailing_active
                        ? "ACTIVE"
                        : "WAITING +0.50%"}
                </b>
            </div>

        </div>
    `;
}


/* ============================================================
   WATCHLIST
   ============================================================ */

function renderWatch(rows) {

    const body = document.getElementById("watchRows");

    if (!body) return;

    if (!rows?.length) {

        body.innerHTML =
            '<tr><td colspan="9">No market data available</td></tr>';

        return;
    }

    const rate = getRate();

    body.innerHTML = rows.map(s => {

        const c = s.checks || {};

        const emaPass =
            c.ema9_above_ema21 &&
            c.ema21_rising;

        const macd =
            c.macd_histogram_positive;

        const vol =
            c.volume_confirmation;

        const live = getLivePrice(
            s.symbol,
            s.price_quote
        );

        const priceINR =
            live && rate
                ? live * rate
                : null;

        return `

            <tr>

                <td>${s.symbol}</td>

                <td>
                    ${live !== null
                        ? NUM(live, 8)
                        : "—"}
                </td>

                <td>
                    ${priceINR !== null
                        ? INR.format(priceINR)
                        : "Unavailable"}
                </td>

                <td>
                    ${pct(s.change_24h_pct)}
                </td>

                <td>
                    ${NUM(s.rsi, 2)}
                </td>

                <td class="${emaPass ? "good" : "bad"}">
                    ${emaPass ? "PASS" : "FAIL"}
                </td>

                <td class="${macd ? "good" : "bad"}">
                    ${macd ? "PASS" : "FAIL"}
                </td>

                <td class="${vol ? "good" : "bad"}">
                    ${vol ? "PASS" : "FAIL"}
                </td>

                <td>
                    ${quality(s)}
                </td>

            </tr>

        `;

    }).join("");
}


/* ============================================================
   TRADE HISTORY
   ============================================================ */

function renderTrades(rows) {

    const body = document.getElementById("tradeRows");

    if (!body) return;

    if (!rows?.length) {

        body.innerHTML =
            '<tr><td colspan="9">No trades yet</td></tr>';

        return;
    }

    body.innerHTML = [...rows]
        .reverse()
        .slice(0, 30)
        .map(t => `

            <tr>

                <td>${time(t.time)}</td>

                <td class="${t.side === "BUY" ? "good" : "bad"}">
                    ${t.side}
                </td>

                <td>${t.symbol}</td>

                <td>${NUM(t.quantity, 8)}</td>

                <td>${NUM(t.price_quote, 8)}</td>

                <td>
                    ${t.price_inr_reference
                        ? INR.format(t.price_inr_reference)
                        : "—"}
                </td>

                <td>
                    ${INR.format(Number(t.fee_inr || 0))}
                </td>

                <td class="${
                    Number(t.realised_pnl_inr) >= 0
                        ? "good"
                        : "bad"
                }">
                    ${INR.format(
                        Number(t.realised_pnl_inr || 0)
                    )}
                </td>

                <td>${t.reason || "—"}</td>

            </tr>

        `).join("");
}


/* ============================================================
   LIVE EQUITY CALCULATION
   ============================================================ */

function calculateLiveEquity(data) {

    const rate = getRate();

    const cash = Number(data.cash_inr || 0);

    let marketValue = 0;

    let unrealised = 0;

    for (const p of data.positions || []) {

        const live = getLivePrice(
            p.symbol,
            data.market?.live_prices_usdt?.[p.symbol]
        );

        if (!live || !rate) continue;

        const quantity = Number(p.quantity || 0);

        const originalQuantity = Math.max(
            Number(p.original_quantity || 0),
            1e-18
        );

        const entryPrice = Number(
            p.entry_price_inr || 0
        );

        const entryFee = Number(
            p.entry_fee_inr || 0
        );

        const value =
            quantity * live * rate;

        const estimatedExitFee =
            value * 0.001;

        const entryCost =
            quantity * entryPrice;

        const entryFeeShare =
            entryFee *
            quantity /
            originalQuantity;

        marketValue += value;

        unrealised +=
            value -
            estimatedExitFee -
            entryCost -
            entryFeeShare;
    }

    return {

        cash_inr: cash,

        position_market_value_inr: marketValue,

        equity_inr: cash + marketValue,

        unrealised_pnl_inr: unrealised
    };
}


/* ============================================================
   DASHBOARD RENDER
   ============================================================ */

function renderDashboard() {

    if (!dashboardData) return;

    const d = dashboardData;

    const m = d.market || {};

    const e = calculateLiveEquity(d);

    const fx = m.usdt_inr || {};

    set(
        "botStatus",
        d.bot_status || "UNKNOWN"
    );

    set(
        "initial",
        INR.format(Number(d.initial_balance_inr || 0))
    );

    set(
        "cash",
        INR.format(e.cash_inr)
    );

    set(
        "equity",
        INR.format(e.equity_inr)
    );

    set(
        "realised",
        INR.format(
            Number(d.realised_pnl_inr || 0)
        )
    );

    set(
        "unrealised",
        INR.format(e.unrealised_pnl_inr)
    );

    set(
        "fees",
        INR.format(
            Number(d.total_fees_inr || 0)
        )
    );

    set(
        "btc",
        m.btc_market || "—"
    );

    set(
        "rate",
        fx.mid
            ? `₹${NUM(fx.mid, 6)} / USDT`
            : "Unavailable"
    );

    set(
        "buyRate",
        fx.buy
            ? `₹${NUM(fx.buy, 6)}`
            : "Unavailable"
    );

    set(
        "sellRate",
        fx.sell
            ? `₹${NUM(fx.sell, 6)}`
            : "Unavailable"
    );

    set(
        "rateSource",
        fx.source || m.inr_conversion_status || "—"
    );

    set(
        "rateTime",
        time(fx.fetched_at_ist || fx.updated_at)
    );

    set(
        "scanCount",
        m.scan_count ?? "—"
    );

    set(
        "buySignals",
        m.buy_signal_count ?? "—"
    );

    set(
        "sessionStart",
        time(d.session?.start_ist)
    );

    set(
        "sessionEnd",
        time(d.session?.end_ist)
    );

    set(
        "sessionStatus",
        d.session?.status || "—"
    );

    set(
        "lastUpdate",
        time(d.last_update)
    );

    renderPosition(d.positions, m);

    renderWatch(d.watchlist || []);

    renderTrades(d.trades || []);
}


/* ============================================================
   LOAD TRADING JSON
   ============================================================ */

async function refreshData() {

    if (dataUpdating) return;

    dataUpdating = true;

    try {

        const response = await fetch(
            `${DATA_URL}?t=${Date.now()}`,
            {
                cache: "no-store"
            }
        );

        if (!response.ok) {

            throw new Error(
                `HTTP ${response.status}`
            );
        }

        const data = await response.json();

        dashboardData = data;

        renderDashboard();

        // Immediately fetch prices for latest symbols.

        refreshLivePrices();

    } catch (error) {

        console.error(
            "DASHBOARD DATA ERROR:",
            error
        );

        set(
            "botStatus",
            "DATA FILE UNAVAILABLE"
        );

    } finally {

        dataUpdating = false;
    }
}


/* ============================================================
   START DASHBOARD
   ============================================================ */

// Trading JSON: every 10 seconds.

refreshData();

setInterval(
    refreshData,
    10000
);


// Binance prices: every 3 seconds.

setInterval(
    refreshLivePrices,
    3000
);