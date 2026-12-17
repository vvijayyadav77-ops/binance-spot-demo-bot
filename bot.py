import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path
from datetime import datetime, timezone

# =========================================================
# MOMENTUM-ONLY LONG PAPER BOT
# 90% AVAILABLE CASH POSITION SIZE
# One position | SL 1.5% | TP 4.5%
# 30-minute continuous loss exit
# 2-hour holding time exit
# Public Binance market data only. No real orders.
# =========================================================

BASE_URL = "https://data-api.binance.vision"
DATA_FILE = Path("data/trading_data.json")

INITIAL_BALANCE_INR = float(
    os.getenv("INITIAL_BALANCE_INR", "10000")
)

USDT_INR = float(os.getenv("USDT_INR", "90"))
FEE_RATE = float(os.getenv("FEE_RATE", "0.001"))

# USE 90% OF AVAILABLE CASH
POSITION_FRACTION = float(
    os.getenv("POSITION_FRACTION", "0.90")
)

MAX_OPEN_POSITIONS = 1

INTERVAL = "5m"
MAX_COINS = int(os.getenv("MAX_COINS", "100"))

CHECK_INTERVAL = 1
SCAN_INTERVAL = int(os.getenv("SCAN_INTERVAL", "60"))

LOSS_TIMEOUT_SECONDS = 30 * 60
HOLD_TIMEOUT_SECONDS = 2 * 60 * 60

STOP_LOSS_PCT = 0.015
TAKE_PROFIT_PCT = 0.045

BTC_MARKET_FILTER = True

TRAILING_ACTIVATION_PCT = 0.010
TRAILING_DISTANCE_PCT = 0.0075

PROFIT_LOCK_LEVELS = [
    (0.010, 0.0025),
    (0.015, 0.0060),
    (0.020, 0.0100),
    (0.025, 0.0150),
]

EXCLUDED = {
    "USDCUSDT",
    "FDUSDUSDT",
    "TUSDUSDT",
    "USDPUSDT",
    "DAIUSDT",
    "EURUSDT",
    "BTTCUSDT",
}


# =========================================================
# BASIC FUNCTIONS
# =========================================================

def now_iso():
    return datetime.now(timezone.utc).isoformat()


def api_get(path, params=None, timeout=12):

    query = urllib.parse.urlencode(params or {})

    url = BASE_URL + path + (
        ("?" + query) if query else ""
    )

    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 PaperTradingBot/1.0"
        }
    )

    with urllib.request.urlopen(
        req,
        timeout=timeout
    ) as response:

        return json.loads(
            response.read().decode("utf-8")
        )


def money(value):
    return round(float(value or 0), 8)


# =========================================================
# LOAD STATE
# =========================================================

def load_state():

    DATA_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    if DATA_FILE.exists():

        try:

            with DATA_FILE.open(
                "r",
                encoding="utf-8"
            ) as f:

                state = json.load(f)

            state.setdefault(
                "cash_inr",
                INITIAL_BALANCE_INR
            )

            state.setdefault(
                "realised_pnl_inr",
                0.0
            )

            state.setdefault(
                "total_fees_inr",
                0.0
            )

            state.setdefault("positions", [])
            state.setdefault("trades", [])

            state.setdefault(
                "peak_equity_inr",
                INITIAL_BALANCE_INR
            )

            state.setdefault(
                "market_watchlist",
                []
            )

            state.setdefault(
                "strategy_stats",
                {
                    "momentum": {
                        "trades": 0,
                        "realised_pnl_inr": 0.0
                    }
                }
            )

            state.setdefault(
                "session_status",
                "RUNNING"
            )

            state.setdefault(
                "session_started_at",
                now_iso()
            )

            state.pop("entries_paused", None)
            state.pop("last_manual_action", None)
            state.pop("last_command_id", None)
            state.pop("control", None)

            if len(state["positions"]) > MAX_OPEN_POSITIONS:

                raise RuntimeError(
                    "Saved data contains more than one open position."
                )

            return state

        except RuntimeError:
            raise

        except Exception as exc:

            raise RuntimeError(
                f"Could not read {DATA_FILE}: {exc}"
            ) from exc

    return {

        "cash_inr": INITIAL_BALANCE_INR,

        "realised_pnl_inr": 0.0,

        "total_fees_inr": 0.0,

        "positions": [],

        "trades": [],

        "peak_equity_inr": INITIAL_BALANCE_INR,

        "market_watchlist": [],

        "strategy_stats": {
            "momentum": {
                "trades": 0,
                "realised_pnl_inr": 0.0
            }
        },

        "session_status": "RUNNING",

        "session_started_at": now_iso(),

        "last_scan": None,

        "btc_trend": "DATA UNAVAILABLE",
    }


# =========================================================
# SAVE DASHBOARD DATA
# =========================================================

def save_state(
    state,
    bot_status="RUNNING",
    error=None
):

    positions = state["positions"]

    unrealised = sum(
        float(p.get("unrealised_pnl_inr", 0))
        for p in positions
    )

    equity = float(state["cash_inr"]) + sum(

        float(p.get("quantity", 0))
        * float(
            p.get(
                "current_price_usdt",
                p["entry_price_usdt"]
            )
        )
        * USDT_INR

        for p in positions
    )

    state["updated_at"] = now_iso()

    state["bot_status"] = bot_status

    state["error"] = error

    state["account"] = {

        "cash_inr": money(
            state["cash_inr"]
        ),

        "equity_inr": money(equity),

        "total_pnl_inr": money(
            equity - INITIAL_BALANCE_INR
        ),

        "realised_pnl_inr": money(
            state["realised_pnl_inr"]
        ),

        "unrealised_pnl_inr": money(
            unrealised
        ),

        "total_fees_inr": money(
            state["total_fees_inr"]
        ),

        "peak_equity_inr": money(
            max(
                state.get(
                    "peak_equity_inr",
                    INITIAL_BALANCE_INR
                ),
                equity
            )
        ),
    }

    state["peak_equity_inr"] = (
        state["account"]["peak_equity_inr"]
    )

    state["config"] = {

        "initial_balance_inr": INITIAL_BALANCE_INR,

        "position_fraction": POSITION_FRACTION * 100,

        "max_open_positions": MAX_OPEN_POSITIONS,

        "stop_loss_pct": STOP_LOSS_PCT * 100,

        "take_profit_pct": TAKE_PROFIT_PCT * 100,

        "loss_timeout_minutes": 30,

        "holding_timeout_minutes": 120,

        "profit_shield": True,

        "btc_market_filter": BTC_MARKET_FILTER,

        "strategy": "MOMENTUM",

        "paper_trading": True,

        "short_enabled": False,
    }

    state["market"] = {

        "btc_trend": state.get(
            "btc_trend",
            "DATA UNAVAILABLE"
        )
    }

    state.pop("control", None)
    state.pop("entries_paused", None)
    state.pop("last_manual_action", None)

    tmp = DATA_FILE.with_suffix(".tmp")

    with tmp.open(
        "w",
        encoding="utf-8"
    ) as f:

        json.dump(
            state,
            f,
            indent=2
        )

    tmp.replace(DATA_FILE)


# =========================================================
# INDICATORS
# =========================================================

def ema(values, period):

    if len(values) < period:
        return None

    alpha = 2 / (period + 1)

    result = sum(values[:period]) / period

    for value in values[period:]:

        result = (
            alpha * value
            + (1 - alpha) * result
        )

    return result


def rsi(values, period=14):

    if len(values) < period + 1:
        return None

    gains = []
    losses = []

    for i in range(1, period + 1):

        change = values[i] - values[i - 1]

        gains.append(max(change, 0))

        losses.append(max(-change, 0))

    avg_gain = sum(gains) / period

    avg_loss = sum(losses) / period

    for i in range(period + 1, len(values)):

        change = values[i] - values[i - 1]

        avg_gain = (
            avg_gain * (period - 1)
            + max(change, 0)
        ) / period

        avg_loss = (
            avg_loss * (period - 1)
            + max(-change, 0)
        ) / period

    if avg_loss == 0:
        return 100.0

    rs = avg_gain / avg_loss

    return 100 - (100 / (1 + rs))


def macd_histogram(values):

    if len(values) < 35:
        return None

    fast = []
    slow = []

    for end in range(1, len(values) + 1):

        fast.append(
            ema(values[:end], 12)
        )

        slow.append(
            ema(values[:end], 26)
        )

    macd_line = [

        a - b

        for a, b in zip(fast, slow)

        if a is not None and b is not None
    ]

    if len(macd_line) < 9:
        return None

    signal = ema(macd_line, 9)

    return (
        macd_line[-1] - signal
        if signal is not None
        else None
    )


# =========================================================
# MARKET DATA
# =========================================================

def get_closed_candles(
    symbol,
    limit=100
):

    rows = api_get(
        "/api/v3/klines",
        {
            "symbol": symbol,
            "interval": INTERVAL,
            "limit": limit
        }
    )

    rows = rows[:-1]

    closes = [
        float(row[4])
        for row in rows
    ]

    volumes = [
        float(row[5])
        for row in rows
    ]

    return rows, closes, volumes


def analyze_symbol(symbol):

    rows, closes, volumes = get_closed_candles(symbol)

    if len(closes) < 35:
        return None

    e9 = ema(closes, 9)

    e21 = ema(closes, 21)

    previous_e21 = ema(closes[:-1], 21)

    r = rsi(closes, 14)

    macd = macd_histogram(closes)

    avg_volume = sum(
        volumes[-21:-1]
    ) / 20

    volume_ok = (
        volumes[-1] > avg_volume
    )

    bullish = bool(

        e9

        and e21

        and e9 > e21

        and previous_e21

        and e21 > previous_e21
    )

    momentum = bool(

        bullish

        and r is not None

        and 52 <= r <= 70

        and macd is not None

        and macd > 0

        and volume_ok
    )

    return {

        "price": closes[-1],

        "ema9": e9,

        "ema21": e21,

        "rsi": r,

        "macd": macd,

        "volume_ok": volume_ok,

        "bullish": bullish,

        "momentum": momentum,
    }


# =========================================================
# COIN SCANNER
# =========================================================

def get_top_symbols():

    tickers = api_get(
        "/api/v3/ticker/24hr"
    )

    eligible = []

    for ticker in tickers:

        symbol = ticker.get(
            "symbol",
            ""
        )

        if not symbol.endswith("USDT"):
            continue

        if symbol in EXCLUDED:
            continue

        if any(
            tag in symbol
            for tag in (
                "UPUSDT",
                "DOWNUSDT",
                "BULLUSDT",
                "BEARUSDT"
            )
        ):
            continue

        try:

            quote_volume = float(
                ticker.get(
                    "quoteVolume",
                    0
                )
            )

            price = float(
                ticker.get(
                    "lastPrice",
                    0
                )
            )

        except (TypeError, ValueError):

            continue

        if (
            quote_volume >= 1_000_000
            and price > 0
        ):

            eligible.append(
                (quote_volume, symbol, price)
            )

    eligible.sort(
        reverse=True
    )

    symbols = [
        item[1]
        for item in eligible[:MAX_COINS]
    ]

    if "BTCUSDT" not in symbols:
        symbols.append("BTCUSDT")

    return symbols


def get_price(symbol):

    data = api_get(
        "/api/v3/ticker/price",
        {"symbol": symbol},
        timeout=8
    )

    return float(
        data["price"]
    )


# =========================================================
# BTC MARKET FILTER
# =========================================================

def btc_is_bearish():

    try:

        metrics = analyze_symbol(
            "BTCUSDT"
        )

        if not metrics:

            return False, "DATA UNAVAILABLE"

        bearish = (

            metrics["ema9"] < metrics["ema21"]

            and metrics["macd"] is not None

            and metrics["macd"] < 0
        )

        trend = (

            "BEARISH"

            if bearish

            else (

                "BULLISH"

                if metrics["bullish"]

                else "SIDEWAYS"
            )
        )

        return bearish, trend

    except Exception:

        return False, "DATA UNAVAILABLE"


# =========================================================
# OPEN POSITION
# =========================================================

def open_position(
    state,
    symbol,
    metrics
):

    if state["positions"]:
        return

    if (
        BTC_MARKET_FILTER
        and state.get("btc_trend") == "BEARISH"
    ):
        return

    entry = float(
        metrics["price"]
    )

    # USE 90% OF AVAILABLE CASH
    budget = (
        float(state["cash_inr"])
        * POSITION_FRACTION
    )

    if budget < 100:
        return

    fee = budget * FEE_RATE

    principal = budget - fee

    quantity = principal / (
        entry * USDT_INR
    )

    if quantity <= 0:
        return

    state["cash_inr"] -= budget

    state["total_fees_inr"] += fee

    state["positions"] = [

        {

            "symbol": symbol,

            "strategy": "MOMENTUM",

            "side": "LONG",

            "entry_time": now_iso(),

            "entry_timestamp": time.time(),

            "entry_price_usdt": entry,

            "entry_price_inr": money(
                entry * USDT_INR
            ),

            "current_price_usdt": entry,

            "current_price_inr": money(
                entry * USDT_INR
            ),

            "quantity": quantity,

            "invested_inr": money(
                principal
            ),

            "entry_fee_inr": money(
                fee
            ),

            "target_price_inr": money(
                entry
                * (1 + TAKE_PROFIT_PCT)
                * USDT_INR
            ),

            "stop_loss_price_inr": money(
                entry
                * (1 - STOP_LOSS_PCT)
                * USDT_INR
            ),

            "trailing_stop_inr": 0,

            "best_price_usdt": entry,

            "loss_since_ts": None,

            "loss_duration_seconds": 0,

            "profit_shield_active": False,

            "locked_profit_pct": 0,

            "unrealised_pnl_inr": 0,
        }

    ]

    print(
        f"OPEN LONG: {symbol} | "
        f"Budget ₹{budget:.2f} | "
        f"Allocation {POSITION_FRACTION * 100:.0f}%"
    )


# =========================================================
# CLOSE POSITION
# =========================================================

def close_position(
    state,
    price,
    reason
):

    if not state["positions"]:
        return

    position = state["positions"][0]

    quantity = float(
        position["quantity"]
    )

    entry = float(
        position["entry_price_usdt"]
    )

    entry_fee = float(
        position["entry_fee_inr"]
    )

    exit_value = (
        quantity * price * USDT_INR
    )

    exit_fee = (
        exit_value * FEE_RATE
    )

    gross_pnl = (
        (price - entry)
        * quantity
        * USDT_INR
    )

    net_pnl = (
        gross_pnl
        - entry_fee
        - exit_fee
    )

    state["cash_inr"] += (
        exit_value - exit_fee
    )

    state["total_fees_inr"] += exit_fee

    state["realised_pnl_inr"] += net_pnl

    stats = state.setdefault(
        "strategy_stats",
        {}
    ).setdefault(
        "momentum",
        {
            "trades": 0,
            "realised_pnl_inr": 0.0
        }
    )

    stats["trades"] += 1

    stats["realised_pnl_inr"] += net_pnl

    state.setdefault(
        "trades",
        []
    ).append({

        "time": now_iso(),

        "symbol": position["symbol"],

        "strategy": "MOMENTUM",

        "side": "LONG",

        "entry_price_inr": money(
            entry * USDT_INR
        ),

        "exit_price_inr": money(
            price * USDT_INR
        ),

        "gross_pnl_inr": money(
            gross_pnl
        ),

        "net_pnl_inr": money(
            net_pnl
        ),

        "fees_inr": money(
            entry_fee + exit_fee
        ),

        "reason": reason,

    })

    state["trades"] = (
        state["trades"][-500:]
    )

    print(
        f"SQUARE OFF: {position['symbol']} | "
        f"Reason: {reason} | "
        f"Net PNL: ₹{net_pnl:.2f}"
    )

    state["positions"] = []


# =========================================================
# UPDATE OPEN POSITION
# =========================================================

def update_open_position(state):

    if not state["positions"]:
        return

    position = state["positions"][0]

    price = get_price(
        position["symbol"]
    )

    entry = float(
        position["entry_price_usdt"]
    )

    quantity = float(
        position["quantity"]
    )

    entry_fee = float(
        position["entry_fee_inr"]
    )

    current_value = (
        quantity * price * USDT_INR
    )

    estimated_exit_fee = (
        current_value * FEE_RATE
    )

    net_unrealised = (

        (price - entry)
        * quantity
        * USDT_INR

        - entry_fee

        - estimated_exit_fee
    )

    position["current_price_usdt"] = price

    position["current_price_inr"] = money(
        price * USDT_INR
    )

    position["unrealised_pnl_inr"] = money(
        net_unrealised
    )

    # CONTINUOUS LOSS TIMER

    if net_unrealised < 0:

        if not position.get(
            "loss_since_ts"
        ):

            position["loss_since_ts"] = time.time()

        position["loss_duration_seconds"] = int(

            time.time()
            - float(position["loss_since_ts"])
        )

    else:

        position["loss_since_ts"] = None

        position["loss_duration_seconds"] = 0

    if (
        position["loss_duration_seconds"]
        >= LOSS_TIMEOUT_SECONDS
    ):

        close_position(
            state,
            price,
            "30-Minute Continuous Loss Square Off"
        )

        return

    # PROFIT SHIELD

    position["best_price_usdt"] = max(

        float(
            position.get(
                "best_price_usdt",
                entry
            )
        ),

        price
    )

    gain_pct = (
        position["best_price_usdt"] - entry
    ) / entry

    lock_pct = 0.0

    for activation, lock in PROFIT_LOCK_LEVELS:

        if gain_pct >= activation:
            lock_pct = lock

    position["locked_profit_pct"] = (
        lock_pct * 100
    )

    position["profit_shield_active"] = (
        gain_pct >= TRAILING_ACTIVATION_PCT
    )

    trailing = 0

    if position["profit_shield_active"]:

        trailing = (

            float(
                position["best_price_usdt"]
            )

            * (1 - TRAILING_DISTANCE_PCT)
        )

        trailing = max(

            trailing,

            entry * (1 + lock_pct)
        )

        position["trailing_stop_inr"] = money(
            trailing * USDT_INR
        )

    # STOP LOSS AND TARGET

    stop_price = (
        entry * (1 - STOP_LOSS_PCT)
    )

    target_price = (
        entry * (1 + TAKE_PROFIT_PCT)
    )

    if price <= stop_price:

        close_position(
            state,
            price,
            "Stop Loss"
        )

        return

    elif price >= target_price:

        close_position(
            state,
            price,
            "Take Profit 1:3"
        )

        return

    elif trailing and price <= trailing:

        close_position(
            state,
            price,
            "Profit Shield Trailing Stop"
        )

        return

    # 2-HOUR TIME EXIT

    entry_timestamp = float(
        position.get(
            "entry_timestamp",
            time.time()
        )
    )

    holding_seconds = (
        time.time() - entry_timestamp
    )

    position["holding_duration_seconds"] = int(
        holding_seconds
    )

    if holding_seconds >= HOLD_TIMEOUT_SECONDS:

        close_position(
            state,
            price,
            "2-Hour Target Not Reached - Time Exit"
        )

        return


# =========================================================
# MARKET SCANNER
# =========================================================

def scan_market(state):

    symbols = get_top_symbols()

    bullish_list = []

    bearish_list = []

    candidates = []

    btc_bearish, btc_trend = btc_is_bearish()

    state["btc_trend"] = btc_trend

    for symbol in symbols:

        try:

            metrics = analyze_symbol(
                symbol
            )

            if not metrics:
                continue

            item = {

                "symbol": symbol,

                "price": money(
                    metrics["price"] * USDT_INR
                ),

                "price_inr": money(
                    metrics["price"] * USDT_INR
                ),

                "trend": (

                    "BULLISH"

                    if metrics["bullish"]

                    else "BEARISH"
                ),

            }

            if metrics["bullish"]:

                bullish_list.append(item)

            else:

                bearish_list.append(item)

            if metrics["momentum"]:

                candidates.append(
                    (symbol, metrics)
                )

        except Exception as exc:

            print(
                f"Scan skipped {symbol}: {exc}"
            )

    bullish_list.sort(
        key=lambda item: item["symbol"]
    )

    bearish_list.sort(
        key=lambda item: item["symbol"]
    )

    state["market_watchlist"] = (
        bullish_list[:5] + bearish_list[:5]
    )

    state["last_scan"] = now_iso()

    state["last_scan_symbols"] = len(symbols)

    print(
        f"Scan complete. "
        f"BTC={btc_trend}, "
        f"Momentum signals={len(candidates)}, "
        f"open={len(state['positions'])}"
    )

    # NEW ENTRY

    if (

        not state["positions"]

        and not (
            BTC_MARKET_FILTER
            and btc_bearish
        )

        and candidates
    ):

        candidates.sort(

            key=lambda item: (

                float(
                    item[1].get("rsi") or 0
                ),

                float(
                    item[1].get("macd") or 0
                )
            ),

            reverse=True
        )

        open_position(
            state,
            candidates[0][0],
            candidates[0][1]
        )


# =========================================================
# MAIN BOT LOOP
# =========================================================

def main():

    state = load_state()

    print(
        "Momentum LONG-only paper bot started."
    )

    print(
        f"Capital ₹{INITIAL_BALANCE_INR:.2f} | "
        f"Allocation {POSITION_FRACTION * 100:.0f}% | "
        f"Max positions {MAX_OPEN_POSITIONS} | "
        f"SL {STOP_LOSS_PCT * 100:.2f}% | "
        f"TP {TAKE_PROFIT_PCT * 100:.2f}% | "
        f"Loss Exit {LOSS_TIMEOUT_SECONDS // 60} min | "
        f"Time Exit {HOLD_TIMEOUT_SECONDS // 3600} hours"
    )

    next_scan = 0

    while True:

        try:

            # MANAGE EXISTING POSITION FIRST

            if state["positions"]:

                update_open_position(state)

            # SCAN FOR NEW ENTRIES

            if time.time() >= next_scan:

                scan_market(state)

                next_scan = (
                    time.time() + SCAN_INTERVAL
                )

            save_state(
                state,
                "RUNNING"
            )

            time.sleep(
                CHECK_INTERVAL
            )

        except KeyboardInterrupt:

            save_state(
                state,
                "STOPPED"
            )

            print(
                "Bot stopped by user."
            )

            break

        except Exception as exc:

            print(
                "Bot loop error:",
                repr(exc)
            )

            save_state(
                state,
                "RUNNING",
                str(exc)
            )

            time.sleep(5)


# =========================================================
# START
# =========================================================

if __name__ == "__main__":

    main()