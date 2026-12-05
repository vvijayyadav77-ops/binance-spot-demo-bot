// ==========================================
// BINANCE THREE STRATEGY DASHBOARD
// ==========================================

const DATA_URL = "data/trading_data.json";


// ==========================================
// FORMAT FUNCTIONS
// ==========================================

const money = (value) => {

    return "₹" + Number(value || 0).toLocaleString(
        "en-IN",
        {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2
        }
    );

};


const number = (value) => {

    return Number(value || 0).toLocaleString(
        "en-IN",
        {
            maximumFractionDigits: 6
        }
    );

};


function element(id) {

    return document.getElementById(id);

}


function setText(id, value) {

    const node = element(id);

    if (node) {

        node.textContent = value;

    }

}


// ==========================================
// PROFIT / LOSS COLOR
// ==========================================

function setProfitColor(node, value) {

    if (!node) return;

    node.classList.remove(
        "positive",
        "negative"
    );

    if (Number(value) > 0) {

        node.classList.add("positive");

    }

    if (Number(value) < 0) {

        node.classList.add("negative");

    }

}


// ==========================================
// SAFE TABLE CELL
// ==========================================

function createCell(value) {

    const td = document.createElement("td");

    td.textContent = value ?? "—";

    return td;

}


// ==========================================
// ACCOUNT SUMMARY
// ==========================================

function updateAccount(account) {

    setText(
        "equity",
        money(account.equity_inr)
    );

    setText(
        "cash",
        money(account.cash_inr)
    );

    setText(
        "totalPnl",
        money(account.total_pnl_inr)
    );

    setText(
        "realisedPnl",
        money(account.realised_pnl_inr)
    );

    setText(
        "unrealisedPnl",
        money(account.unrealised_pnl_inr)
    );

    setText(
        "fees",
        money(account.total_fees_inr)
    );


    setProfitColor(
        element("totalPnl"),
        account.total_pnl_inr
    );

    setProfitColor(
        element("realisedPnl"),
        account.realised_pnl_inr
    );

    setProfitColor(
        element("unrealisedPnl"),
        account.unrealised_pnl_inr
    );

}


// ==========================================
// OPEN POSITIONS
// ==========================================

function updatePositions(positions, config) {

    const body = element("positionsBody");

    body.replaceChildren();


    if (!positions || positions.length === 0) {

        const tr = document.createElement("tr");

        const td = createCell("No Open Positions");

        td.colSpan = 9;

        tr.appendChild(td);

        body.appendChild(tr);

    } else {

        positions.forEach(position => {

            const tr = document.createElement("tr");

            const values = [

                position.symbol,

                position.strategy,

                position.side,

                money(position.entry_price_inr),

                money(position.current_price_inr),

                money(position.target_price_inr),

                money(position.stop_loss_price_inr),

                money(position.trailing_stop_inr),

                money(position.unrealised_pnl_inr)

            ];


            values.forEach((value, index) => {

                const td = createCell(value);

                if (index === 8) {

                    setProfitColor(
                        td,
                        position.unrealised_pnl_inr
                    );

                }

                tr.appendChild(td);

            });


            body.appendChild(tr);

        });

    }


    const maximum = config?.max_open_positions || 3;

    setText(
        "positionCount",
        positions.length + " / " + maximum
    );

}


// ==========================================
// STRATEGY PERFORMANCE
// ==========================================

function updateStrategies(stats) {

    const strategies = [

        {
            key: "momentum",
            trades: "momentumTrades",
            pnl: "momentumPnl"
        },

        {
            key: "reversal",
            trades: "reversalTrades",
            pnl: "reversalPnl"
        },

        {
            key: "bearish",
            trades: "bearishTrades",
            pnl: "bearishPnl"
        }

    ];


    strategies.forEach(strategy => {

        const data = stats?.[strategy.key] || {};

        const trades = Number(data.trades || 0);

        const pnl = Number(
            data.realised_pnl_inr || 0
        );


        setText(
            strategy.trades,
            trades
        );

        setText(
            strategy.pnl,
            money(pnl)
        );


        setProfitColor(
            element(strategy.pnl),
            pnl
        );

    });

}


// ==========================================
// RECENT TRADES
// ==========================================

function updateTrades(trades) {

    const body = element("tradesBody");

    body.replaceChildren();


    if (!trades || trades.length === 0) {

        const tr = document.createElement("tr");

        const td = createCell("No Trades Yet");

        td.colSpan = 8;

        tr.appendChild(td);

        body.appendChild(tr);

        return;

    }


    trades.slice(-30).reverse().forEach(trade => {

        const tr = document.createElement("tr");


        const values = [

            trade.time,

            trade.symbol,

            trade.strategy,

            trade.side,

            money(trade.entry_price_inr),

            money(trade.exit_price_inr),

            money(trade.net_pnl_inr),

            trade.reason

        ];


        values.forEach((value, index) => {

            const td = createCell(value);

            if (index === 6) {

                setProfitColor(
                    td,
                    trade.net_pnl_inr
                );

            }

            tr.appendChild(td);

        });


        body.appendChild(tr);

    });

}


// ==========================================
// BOT INFORMATION
// ==========================================

function updateBotInfo(data) {

    setText(
        "lastUpdate",
        data.updated_at || "--"
    );

    setText(
        "lastScan",
        data.last_scan || "--"
    );

    setText(
        "marketMode",
        "SPOT + SIMULATED SHORT"
    );

    setText(
        "sessionStatus",
        data.session_status || "--"
    );


    const status = data.bot_status || "UNKNOWN";

    setText(
        "botStatus",
        status
    );


    const dot = element("statusDot");

    if (dot) {

        dot.className = "dot";

        if (status === "RUNNING") {

            dot.classList.add("online");

        } else {

            dot.classList.add("offline");

        }

    }

}


// ==========================================
// MAIN DATA REFRESH
// ==========================================

async function refreshDashboard() {

    try {

        const response = await fetch(
            DATA_URL + "?cache=" + Date.now(),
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


        updateAccount(
            data.account || {}
        );


        updatePositions(
            data.positions || [],
            data.config || {}
        );


        updateStrategies(
            data.strategy_stats || {}
        );


        updateTrades(
            data.trades || []
        );


        updateBotInfo(data);


    } catch (error) {

        console.error(
            "Dashboard Error:",
            error
        );

        setText(
            "botStatus",
            "DATA UNAVAILABLE"
        );

        const dot = element("statusDot");

        if (dot) {

            dot.className = "dot offline";

        }

    }

}


// ==========================================
// AUTO REFRESH
// ==========================================

refreshDashboard();

setInterval(
    refreshDashboard,
    1000
);