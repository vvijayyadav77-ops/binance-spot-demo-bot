import json
import os
import time
import urllib.request
import urllib.parse

from pathlib import Path
from datetime import datetime, timezone, timedelta


# =====================================================
# CONFIGURATION
# =====================================================

DATA_FILE = Path("data/trading_data.json")

INTERVAL = "5m"

MAX_COINS = int(os.getenv("MAX_COINS", "100"))
MAX_OPEN_POSITIONS = int(os.getenv("MAX_OPEN_POSITIONS", "3"))

INITIAL_BALANCE_INR = float(
    os.getenv("INITIAL_BALANCE_INR", "10000")
)

USDT_INR = float(os.getenv("USDT_INR", "90"))

FEE_RATE = float(os.getenv("FEE_RATE", "0.001"))

POSITION_FRACTION = float(
    os.getenv("POSITION_FRACTION", "0.30")
)

STOP_LOSS_PCT = float(
    os.getenv("STOP_LOSS_PCT", "0.015")
)

TAKE_PROFIT_PCT = float(
    os.getenv("TAKE_PROFIT_PCT", "0.03")
)

CHECK_INTERVAL = int(
    os.getenv("CHECK_INTERVAL", "60")
)

SESSION_HOURS = float(
    os.getenv("SESSION_HOURS", "5.7")
)


# =====================================================
# PROFIT SHIELD SETTINGS
# =====================================================

PROFIT_SHIELD_ENABLED = True

# Trailing protection activates after 1% gain.

TRAILING_ACTIVATION = 0.01

# Distance between highest price and trailing stop.

TRAILING_DISTANCE = 0.0075

# Profit lock levels.
# Values represent minimum NET profit targets.

PROFIT_LOCK_LEVELS = [
    (0.010, 0.0025),
    (0.015, 0.0060),
    (0.020, 0.0100),
    (0.025, 0.0150)
]

# Portfolio protection.

PORTFOLIO_DRAWDOWN_PCT = 0.015

# BTC market protection.

BTC_SYMBOL = "BTCUSDT"

BASE_URL = os.getenv(
    "BINANCE_BASE_URL",
    "https://data-api.binance.vision"
)


# =====================================================
# TIME
# =====================================================

def now():

    return datetime.now(timezone.utc).isoformat(
        timespec="seconds"
    )


# =====================================================
# API REQUEST
# =====================================================

def request_json(url):

    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "PaperTradingBot/2.0"
        }
    )

    with urllib.request.urlopen(req, timeout=20) as response:

        return json.loads(
            response.read().decode()
        )


# =====================================================
# DEFAULT STATE
# =====================================================

def default_state():

    return {

        "cash_inr": INITIAL_BALANCE_INR,

        "realised_pnl_inr": 0.0,

        "total_fees_inr": 0.0,

        "positions": [],

        "trades": [],

        "peak_equity_inr": INITIAL_BALANCE_INR,

        "strategy_stats": {

            "momentum": {
                "trades": 0,
                "realised_pnl_inr": 0.0
            },

            "reversal": {
                "trades": 0,
                "realised_pnl_inr": 0.0
            }

        },

        "session_start": now(),

        "session_status": "RUNNING"

    }


# =====================================================
# LOAD STATE
# =====================================================

def load_state():

    if not DATA_FILE.exists():

        return default_state()

    state = json.loads(
        DATA_FILE.read_text()
    )

    defaults = default_state()

    for key, value in defaults.items():

        state.setdefault(key, value)

    # Remove old bearish statistics.

    state["strategy_stats"].pop(
        "bearish",
        None
    )

    for strategy in ("momentum", "reversal"):

        state["strategy_stats"].setdefault(
            strategy,
            {
                "trades": 0,
                "realised_pnl_inr": 0.0
            }
        )

    # Prevent accidental continuation of old short positions.

    if any(
        p.get("side") != "LONG"
        for p in state["positions"]
    ):

        raise RuntimeError(
            "Legacy SHORT position detected. "
            "Close/reset the old paper session before starting "
            "the LONG-only Profit Shield bot."
        )

    return state


# =====================================================
# ACCOUNT EQUITY
# =====================================================

def calculate_equity(state):

    invested = sum(
        p.get("margin_inr", 0)
        for p in state["positions"]
    )

    unrealised = sum(
        p.get("unrealised_pnl_inr", 0)
        for p in state["positions"]
    )

    return (
        state["cash_inr"]
        + invested
        + unrealised
    )


# =====================================================
# SAVE STATE
# =====================================================

def save_state(state, status="RUNNING"):

    unrealised = sum(
        p.get("unrealised_pnl_inr", 0)
        for p in state["positions"]
    )

    invested = sum(
        p.get("margin_inr", 0)
        for p in state["positions"]
    )

    equity = (
        state["cash_inr"]
        + invested
        + unrealised
    )

    state["peak_equity_inr"] = max(
        state.get("peak_equity_inr", INITIAL_BALANCE_INR),
        equity
    )

    state["updated_at"] = now()

    state["bot_status"] = status

    state["account"] = {

        "cash_inr": round(
            state["cash_inr"], 2
        ),

        "equity_inr": round(
            equity, 2
        ),

        "realised_pnl_inr": round(
            state["realised_pnl_inr"], 2
        ),

        "unrealised_pnl_inr": round(
            unrealised, 2
        ),

        "total_pnl_inr": round(
            equity - INITIAL_BALANCE_INR, 2
        ),

        "total_fees_inr": round(
            state["total_fees_inr"], 2
        ),

        "peak_equity_inr": round(
            state["peak_equity_inr"], 2
        )

    }

    state["config"] = {

        "max_coins": MAX_COINS,

        "max_open_positions": MAX_OPEN_POSITIONS,

        "profit_shield": True,

        "btc_market_filter": True,

        "short_strategy": False,

        "portfolio_protection_pct": (
            PORTFOLIO_DRAWDOWN_PCT * 100
        )

    }

    DATA_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    temp_file = DATA_FILE.with_suffix(".tmp")

    temp_file.write_text(
        json.dumps(state, indent=2)
    )

    temp_file.replace(DATA_FILE)


# =====================================================
# MARKET SYMBOLS
# =====================================================

def get_market_symbols():

    data = request_json(
        BASE_URL + "/api/v3/ticker/24hr"
    )

    excluded = (

        "USDCUSDT",
        "FDUSDUSDT",
        "TUSDUSDT",
        "USDPUSDT",
        "DAIUSDT",
        "EURUSDT",
        "BTTCUSDT"

    )

    coins = []

    for item in data:

        symbol = item.get("symbol", "")

        if not symbol.endswith("USDT"):
            continue

        if symbol in excluded:
            continue

        if symbol.startswith(
            ("UP", "DOWN", "BULL", "BEAR")
        ):
            continue

        volume = float(
            item.get("quoteVolume", 0)
        )

        if volume < 1000000:
            continue

        coins.append(item)

    coins.sort(
        key=lambda x: float(
            x.get("quoteVolume", 0)
        ),
        reverse=True
    )

    symbols = [
        coin["symbol"]
        for coin in coins[:MAX_COINS]
    ]

    # BTC must always be scanned.

    if BTC_SYMBOL not in symbols:

        symbols.append(BTC_SYMBOL)

    return symbols


# =====================================================
# CANDLES
# =====================================================

def get_candles(symbol):

    params = urllib.parse.urlencode({

        "symbol": symbol,

        "interval": INTERVAL,

        "limit": 60

    })

    url = (
        BASE_URL
        + "/api/v3/klines?"
        + params
    )

    rows = request_json(url)

    # Ignore incomplete candle.

    if len(rows) > 2:

        rows = rows[:-1]

    return rows


# =====================================================
# EMA
# =====================================================

def calculate_ema(values, period):

    if not values:
        return 0

    multiplier = 2 / (period + 1)

    result = values[0]

    for value in values[1:]:

        result = (
            value * multiplier
            + result * (1 - multiplier)
        )

    return result


# =====================================================
# RSI
# =====================================================

def calculate_rsi(closes):

    if len(closes) < 15:
        return 50

    changes = [

        closes[i] - closes[i - 1]

        for i in range(
            len(closes) - 14,
            len(closes)
        )

    ]

    gains = [
        max(change, 0)
        for change in changes
    ]

    losses = [
        max(-change, 0)
        for change in changes
    ]

    avg_gain = sum(gains) / 14

    avg_loss = sum(losses) / 14

    if avg_loss == 0:
        return 100

    rs = avg_gain / avg_loss

    return 100 - (100 / (1 + rs))


# =====================================================
# INDICATORS
# =====================================================

def calculate_indicators(rows):

    if len(rows) < 40:
        return None

    closes = [
        float(row[4])
        for row in rows
    ]

    volumes = [
        float(row[5])
        for row in rows
    ]

    price = closes[-1]

    previous_price = closes[-2]

    ema9 = calculate_ema(
        closes[-30:],
        9
    )

    ema21 = calculate_ema(
        closes[-40:],
        21
    )

    previous_ema21 = calculate_ema(
        closes[-41:-1],
        21
    ) if len(closes) >= 41 else ema21

    rsi = calculate_rsi(closes)

    previous_rsi = calculate_rsi(
        closes[:-1]
    )

    macd_now = (
        calculate_ema(closes[-26:], 12)
        -
        calculate_ema(closes[-26:], 26)
    )

    macd_previous = (
        calculate_ema(closes[-27:-1], 12)
        -
        calculate_ema(closes[-27:-1], 26)
    )

    bullish_macd = (
        macd_now > 0
        and macd_now > macd_previous
    )

    bearish_macd = (
        macd_now < 0
        and macd_now < macd_previous
    )

    average_volume = sum(
        volumes[-22:-2]
    ) / 20

    volume_confirmed = (
        volumes[-2] > average_volume
    )

    return {

        "price": price,

        "previous_price": previous_price,

        "ema9": ema9,

        "ema21": ema21,

        "ema21_up": (
            ema21 > previous_ema21
        ),

        "rsi": rsi,

        "previous_rsi": previous_rsi,

        "bullish_macd": bullish_macd,

        "bearish_macd": bearish_macd,

        "volume_confirmed": volume_confirmed

    }


# =====================================================
# BTC MARKET PROTECTION
# =====================================================

def btc_market_is_bearish(m):

    if not m:
        return True

    bearish = (

        m["ema9"] < m["ema21"]

        and not m["ema21_up"]

        and m["bearish_macd"]

    )

    return bearish


# =====================================================
# STRATEGY SIGNALS
# =====================================================

def get_strategy_signal(m):

    # MOMENTUM LONG

    momentum = (

        m["ema9"] > m["ema21"]

        and m["ema21_up"]

        and 52 <= m["rsi"] <= 70

        and m["bullish_macd"]

        and m["volume_confirmed"]

    )

    if momentum:

        return "momentum"


    # REVERSAL LONG

    reversal = (

        m["previous_rsi"] < 35

        and m["rsi"] >= 35

        and m["price"] > m["previous_price"]

        and m["bullish_macd"]

        and m["volume_confirmed"]

    )

    if reversal:

        return "reversal"

    return None


# =====================================================
# OPEN LONG POSITION
# =====================================================

def open_position(
    state,
    symbol,
    strategy,
    price
):

    if len(state["positions"]) >= MAX_OPEN_POSITIONS:
        return

    if any(
        p["symbol"] == symbol
        for p in state["positions"]
    ):
        return

    budget = min(

        state["cash_inr"],

        INITIAL_BALANCE_INR * POSITION_FRACTION

    )

    if budget < 100:
        return

    entry_fee = budget * FEE_RATE

    margin = budget - entry_fee

    quantity = margin / price

    target = price * (
        1 + TAKE_PROFIT_PCT
    )

    stop = price * (
        1 - STOP_LOSS_PCT
    )

    state["cash_inr"] -= budget

    state["total_fees_inr"] += entry_fee

    position = {

        "symbol": symbol,

        "side": "LONG",

        "strategy": strategy,

        "entry_price_inr": price,

        "current_price_inr": price,

        "qty": quantity,

        "margin_inr": margin,

        "entry_fee_inr": entry_fee,

        "target_price_inr": target,

        "stop_loss_price_inr": stop,

        "trailing_stop_inr": stop,

        "best_price_inr": price,

        "profit_shield_active": False,

        "locked_profit_pct": 0,

        "unrealised_pnl_inr": (
            -price * quantity * FEE_RATE
        )

    }

    state["positions"].append(position)

    print(
        "LONG ENTRY:",
        strategy,
        symbol,
        round(price, 4)
    )


# =====================================================
# PROFIT SHIELD
# =====================================================

def update_position(position, price):

    entry = position["entry_price_inr"]

    position["current_price_inr"] = price

    qty = position["qty"]

    # LONG ONLY

    gross_pnl = (
        price - entry
    ) * qty

    exit_fee = (
        price * qty * FEE_RATE
    )

    net_pnl = (
        gross_pnl
        - exit_fee
        - position["entry_fee_inr"]
    )

    position["unrealised_pnl_inr"] = (
        gross_pnl - exit_fee
    )

    # Update highest price.

    position["best_price_inr"] = max(

        position["best_price_inr"],

        price

    )

    best_price = position["best_price_inr"]

    best_gain = (
        best_price / entry
    ) - 1

    # Original stop loss.

    stop = position["stop_loss_price_inr"]

    # =================================================
    # PROFIT LOCK
    # =================================================

    if PROFIT_SHIELD_ENABLED:

        if best_gain >= TRAILING_ACTIVATION:

            position["profit_shield_active"] = True

            # Dynamic trailing stop.

            trailing_stop = (
                best_price
                * (1 - TRAILING_DISTANCE)
            )

            stop = max(
                stop,
                trailing_stop
            )

            # Fee-adjusted profit locking.

            for activation, net_lock in PROFIT_LOCK_LEVELS:

                if best_gain >= activation:

                    gross_lock = (
                        net_lock
                        + 2 * FEE_RATE
                    ) / (1 - FEE_RATE)

                    locked_price = (
                        entry * (1 + gross_lock)
                    )

                    stop = max(
                        stop,
                        locked_price
                    )

                    position["locked_profit_pct"] = (
                        net_lock * 100
                    )

            position["trailing_stop_inr"] = stop

    # =================================================
    # EXIT CONDITIONS
    # =================================================

    if price <= stop:

        if position.get("profit_shield_active"):

            return "Profit Shield - Trailing Stop"

        return "Stop Loss"

    if price >= position["target_price_inr"]:

        return "Take Profit"

    return None


# =====================================================
# CLOSE POSITION
# =====================================================

def close_position(
    state,
    position,
    price,
    reason
):

    entry = position["entry_price_inr"]

    qty = position["qty"]

    gross_pnl = (
        price - entry
    ) * qty

    exit_fee = (
        price * qty * FEE_RATE
    )

    net_pnl = (

        gross_pnl

        - position["entry_fee_inr"]

        - exit_fee

    )

    state["cash_inr"] += (

        position["margin_inr"]

        + gross_pnl

        - exit_fee

    )

    state["total_fees_inr"] += exit_fee

    state["realised_pnl_inr"] += net_pnl

    strategy = position["strategy"]

    stats = state["strategy_stats"][strategy]

    stats["trades"] += 1

    stats["realised_pnl_inr"] += net_pnl

    state["trades"].append({

        "time": now(),

        "symbol": position["symbol"],

        "strategy": strategy,

        "side": "SELL",

        "entry_price_inr": entry,

        "exit_price_inr": price,

        "gross_pnl_inr": gross_pnl,

        "net_pnl_inr": net_pnl,

        "fees_inr": (
            position["entry_fee_inr"] + exit_fee
        ),

        "reason": reason

    })

    state["trades"] = state["trades"][-200:]

    state["positions"].remove(position)

    print(
        "POSITION CLOSED:",
        position["symbol"],
        reason,
        "NET PNL:",
        round(net_pnl, 2)
    )


# =====================================================
# WEAK MARKET EXIT
# =====================================================

def check_weak_positions(
    state,
    metrics,
    btc_bearish,
    prices
):

    if not btc_bearish:
        return

    for position in list(state["positions"]):

        m = metrics.get(
            position["symbol"]
        )

        price = prices.get(
            position["symbol"]
        )

        if not m or price is None:
            continue

        # Exit only if BTC and individual coin
        # both show weakness.

        coin_weak = (

            m["ema9"] < m["ema21"]

            and not m["ema21_up"]

            and m["bearish_macd"]

        )

        if coin_weak:

            close_position(

                state,

                position,

                price,

                "BTC Crash Protection - Weak Coin"

            )


# =====================================================
# PORTFOLIO PROFIT PROTECTION
# =====================================================

def check_portfolio_protection(
    state,
    prices
):

    equity = calculate_equity(state)

    peak = state.get(
        "peak_equity_inr",
        INITIAL_BALANCE_INR
    )

    if equity > peak:

        peak = equity

        state["peak_equity_inr"] = peak

    drawdown = (
        peak - equity
    ) / peak if peak > 0 else 0

    if drawdown < PORTFOLIO_DRAWDOWN_PCT:

        return False

    print(
        "PORTFOLIO PROTECTION ACTIVATED!",
        "Drawdown:",
        round(drawdown * 100, 2),
        "%"
    )

    for position in list(state["positions"]):

        price = prices.get(
            position["symbol"],
            position["current_price_inr"]
        )

        close_position(

            state,

            position,

            price,

            "Portfolio Profit Protection"

        )

    return True


# =====================================================
# MAIN TRADING LOOP
# =====================================================

def main():

    state = load_state()

    start_time = datetime.now(timezone.utc)

    deadline = start_time + timedelta(
        hours=SESSION_HOURS
    )

    state["session_start"] = now()

    state["session_status"] = "RUNNING"

    save_state(state)

    print("----------------------------------")
    print("PROFIT SHIELD PAPER BOT STARTED")
    print("----------------------------------")

    print("Momentum: ON")
    print("Reversal: ON")
    print("Shorting: OFF")
    print("BTC Protection: ON")
    print("Profit Lock: ON")
    print("Dynamic Trailing: ON")
    print("Portfolio Protection: ON")
    print("Live Orders: DISABLED")

    print("----------------------------------")

    while datetime.now(timezone.utc) < deadline:

        try:

            print("Scanning market...")

            symbols = get_market_symbols()

            prices = {}

            metrics = {}

            for symbol in symbols:

                try:

                    rows = get_candles(symbol)

                    m = calculate_indicators(rows)

                    if not m:
                        continue

                    metrics[symbol] = m

                    prices[symbol] = (
                        m["price"] * USDT_INR
                    )

                except Exception as error:

                    print(
                        "COIN ERROR:",
                        symbol,
                        str(error)[:150]
                    )

            # =========================================
            # BTC TREND
            # =========================================

            btc_metrics = metrics.get(
                BTC_SYMBOL
            )

            btc_bearish = btc_market_is_bearish(
                btc_metrics
            )

            if btc_metrics:

                print(
                    "BTC TREND:",
                    "BEARISH" if btc_bearish else "NOT BEARISH"
                )

            else:

                print(
                    "BTC DATA UNAVAILABLE - NEW ENTRIES PAUSED"
                )

            # =========================================
            # UPDATE OPEN POSITIONS
            # =========================================

            for position in list(state["positions"]):

                price = prices.get(
                    position["symbol"]
                )

                if price is None:
                    continue

                reason = update_position(
                    position,
                    price
                )

                if reason:

                    close_position(

                        state,

                        position,

                        price,

                        reason

                    )

            # =========================================
            # BTC CRASH PROTECTION
            # =========================================

            check_weak_positions(

                state,

                metrics,

                btc_bearish,

                prices

            )

            # =========================================
            # PORTFOLIO PROTECTION
            # =========================================

            portfolio_locked = check_portfolio_protection(

                state,

                prices

            )

            # =========================================
            # NEW LONG ENTRIES
            # =========================================

            if btc_metrics is not None and not btc_bearish and not portfolio_locked:

                for symbol, m in metrics.items():

                    if symbol == BTC_SYMBOL:
                        continue

                    if len(state["positions"]) >= MAX_OPEN_POSITIONS:
                        break

                    if any(
                        p["symbol"] == symbol
                        for p in state["positions"]
                    ):
                        continue

                    strategy = get_strategy_signal(m)

                    if strategy is None:
                        continue

                    open_position(

                        state,

                        symbol,

                        strategy,

                        m["price"] * USDT_INR

                    )

            else:

                print(
                    "NEW ENTRIES PAUSED - BTC / PORTFOLIO PROTECTION"
                )

            state["last_scan"] = now()

            state["session_status"] = "RUNNING"

            save_state(
                state,
                "RUNNING"
            )

            print(
                "Scan complete.",
                "Open positions:",
                len(state["positions"]),

                "Equity:",
                round(calculate_equity(state), 2)
            )

        except Exception as error:

            print(
                "BOT LOOP ERROR:",
                repr(error)
            )

            save_state(
                state,
                "RUNNING"
            )

        time.sleep(CHECK_INTERVAL)

    # =============================================
    # SESSION END AUTOMATIC SQUARE OFF
    # =============================================

    print(
        "SESSION END - AUTOMATIC SQUARE OFF"
    )

    for position in list(state["positions"]):

        try:

            rows = get_candles(
                position["symbol"]
            )

            m = calculate_indicators(rows)

            if m:

                price = m["price"] * USDT_INR

            else:

                price = position["current_price_inr"]

        except Exception:

            price = position["current_price_inr"]

        close_position(

            state,

            position,

            price,

            "Session End - Automatic Square Off"

        )

    state["session_status"] = "COMPLETED"

    save_state(
        state,
        "STOPPED"
    )

    print("----------------------------------")
    print("PROFIT SHIELD SESSION COMPLETED")
    print("ALL POSITIONS CLOSED")
    print("----------------------------------")


# =====================================================
# START
# =====================================================

if __name__ == "__main__":

    main()