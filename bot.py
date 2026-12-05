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

SHORT_ENABLED = (
    os.getenv("PAPER_SHORT_ENABLED", "true").lower() == "true"
)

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
            "User-Agent": "PaperTradingBot/1.0"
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

        "strategy_stats": {

            "momentum": {
                "trades": 0,
                "realised_pnl_inr": 0.0
            },

            "reversal": {
                "trades": 0,
                "realised_pnl_inr": 0.0
            },

            "bearish": {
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

    try:

        state = json.loads(
            DATA_FILE.read_text()
        )

        defaults = default_state()

        for key, value in defaults.items():

            state.setdefault(key, value)

        for strategy in (
            "momentum",
            "reversal",
            "bearish"
        ):

            state["strategy_stats"].setdefault(
                strategy,
                {
                    "trades": 0,
                    "realised_pnl_inr": 0.0
                }
            )

        return state

    except Exception as error:

        print("STATE ERROR:", error)

        raise


# =====================================================
# SAVE STATE
# =====================================================

def save_state(state, status="RUNNING"):

    unrealised = sum(
        p.get("unrealised_pnl_inr", 0)
        for p in state["positions"]
    )

    invested_margin = sum(
        p.get("margin_inr", 0)
        for p in state["positions"]
    )

    equity = (
        state["cash_inr"]
        + invested_margin
        + unrealised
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
        )

    }

    state["config"] = {

        "max_coins": MAX_COINS,

        "max_open_positions": MAX_OPEN_POSITIONS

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
# MARKET DATA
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

    return [
        coin["symbol"]
        for coin in coins[:MAX_COINS]
    ]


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

    # Incomplete candle ko ignore karo.

    if len(rows) > 2:

        rows = rows[:-1]

    return rows


# =====================================================
# INDICATORS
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
    ) if len(closes) >= 27 else macd_now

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
# STRATEGY SIGNALS
# =====================================================

def get_strategy_signal(m):

    # MOMENTUM STRATEGY

    momentum = (

        m["ema9"] > m["ema21"]

        and m["ema21_up"]

        and 52 <= m["rsi"] <= 70

        and m["bullish_macd"]

        and m["volume_confirmed"]

    )

    if momentum:

        return "LONG", "momentum"


    # REVERSAL STRATEGY
    # Oversold se recovery ki confirmation.

    reversal = (

        m["previous_rsi"] < 35

        and m["rsi"] >= 35

        and m["price"] > m["previous_price"]

        and m["bullish_macd"]

        and m["volume_confirmed"]

    )

    if reversal:

        return "LONG", "reversal"


    # BEARISH / SHORT PAPER STRATEGY

    bearish = (

        SHORT_ENABLED

        and m["ema9"] < m["ema21"]

        and not m["ema21_up"]

        and 30 <= m["rsi"] <= 48

        and m["bearish_macd"]

        and m["volume_confirmed"]

    )

    if bearish:

        return "SHORT", "bearish"


    return None


# =====================================================
# OPEN POSITION
# =====================================================

def open_position(
    state,
    symbol,
    side,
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

    if side == "LONG":

        margin = budget - entry_fee

        quantity = margin / price

        target = price * (
            1 + TAKE_PROFIT_PCT
        )

        stop = price * (
            1 - STOP_LOSS_PCT
        )

    else:

        margin = budget

        quantity = margin / price

        target = price * (
            1 - TAKE_PROFIT_PCT
        )

        stop = price * (
            1 + STOP_LOSS_PCT
        )

    if side == "LONG":

        state["cash_inr"] -= budget

    else:

        state["cash_inr"] -= (
            margin + entry_fee
        )

    state["total_fees_inr"] += entry_fee

    position = {

        "symbol": symbol,

        "side": side,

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

        "unrealised_pnl_inr": -entry_fee

    }

    state["positions"].append(position)

    print(
        "PAPER ENTRY:",
        side,
        strategy,
        symbol,
        round(price, 4)
    )


# =====================================================
# UPDATE POSITION
# =====================================================

def update_position(position, price):

    position["current_price_inr"] = price

    is_long = position["side"] == "LONG"

    direction = 1 if is_long else -1

    gross_pnl = (

        price - position["entry_price_inr"]

    ) * position["qty"] * direction

    estimated_exit_fee = (
        price * position["qty"] * FEE_RATE
    )

    # Entry fee is already deducted from available cash.

    position["unrealised_pnl_inr"] = (
        gross_pnl - estimated_exit_fee
    )

    if is_long:

        position["best_price_inr"] = max(

            position["best_price_inr"],

            price

        )

        new_trailing = (
            position["best_price_inr"]
            * (1 - STOP_LOSS_PCT)
        )

        position["trailing_stop_inr"] = max(

            position["trailing_stop_inr"],

            new_trailing

        )

        if price <= position["trailing_stop_inr"]:

            return "Trailing Stop Loss"

        if price >= position["target_price_inr"]:

            return "Take Profit"

    else:

        position["best_price_inr"] = min(

            position["best_price_inr"],

            price

        )

        new_trailing = (
            position["best_price_inr"]
            * (1 + STOP_LOSS_PCT)
        )

        position["trailing_stop_inr"] = min(

            position["trailing_stop_inr"],

            new_trailing

        )

        if price >= position["trailing_stop_inr"]:

            return "Trailing Stop Loss"

        if price <= position["target_price_inr"]:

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

    is_long = position["side"] == "LONG"

    direction = 1 if is_long else -1

    gross_pnl = (

        price - position["entry_price_inr"]

    ) * position["qty"] * direction

    exit_fee = (
        price * position["qty"] * FEE_RATE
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

    stats = state["strategy_stats"][
        position["strategy"]
    ]

    stats["trades"] += 1

    stats["realised_pnl_inr"] += net_pnl

    state["trades"].append({

        "time": now(),

        "symbol": position["symbol"],

        "strategy": position["strategy"],

        "side": (
            "SELL"
            if is_long
            else "BUY TO COVER"
        ),

        "entry_price_inr": position["entry_price_inr"],

        "exit_price_inr": price,

        "net_pnl_inr": net_pnl,

        "reason": reason

    })

    # Keep recent history manageable.

    state["trades"] = state["trades"][-200:]

    state["positions"].remove(position)

    print(
        "POSITION CLOSED:",
        position["symbol"],
        reason,
        "PNL:",
        round(net_pnl, 2)
    )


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
    print("THREE STRATEGY PAPER BOT STARTED")
    print("Momentum: ON")
    print("Reversal: ON")
    print("Bearish Short Simulation:", SHORT_ENABLED)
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

            # UPDATE OPEN POSITIONS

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

            # FIND NEW ENTRIES

            for symbol, m in metrics.items():

                if len(state["positions"]) >= MAX_OPEN_POSITIONS:
                    break

                if any(
                    p["symbol"] == symbol
                    for p in state["positions"]
                ):
                    continue

                signal = get_strategy_signal(m)

                if signal is None:
                    continue

                side, strategy = signal

                open_position(

                    state,

                    symbol,

                    side,

                    strategy,

                    m["price"] * USDT_INR

                )

            state["last_scan"] = now()

            state["session_status"] = "RUNNING"

            save_state(state, "RUNNING")

            print(
                "Scan complete.",
                "Open positions:",
                len(state["positions"])
            )

        except Exception as error:

            print(
                "BOT LOOP ERROR:",
                repr(error)
            )

            save_state(state, "RUNNING")

        time.sleep(CHECK_INTERVAL)

    # =================================================
    # SESSION END AUTOMATIC SQUARE OFF
    # =================================================

    print("Session ending. Closing all paper positions...")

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

    save_state(state, "STOPPED")

    print("----------------------------------")
    print("PAPER TRADING SESSION COMPLETED")
    print("ALL POSITIONS CLOSED")
    print("----------------------------------")


# =====================================================
# START
# =====================================================

if __name__ == "__main__":

    main()