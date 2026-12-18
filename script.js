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

    const rate