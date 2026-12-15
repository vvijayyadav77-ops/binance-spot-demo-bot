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

STOP_LOSS_PCT = 0.015

TAKE_PROFIT_PCT = 0.03

CHECK_INTERVAL = int(
    os.getenv("CHECK_INTERVAL", "60")
)

SESSION_HOURS = float(
    os.getenv("SESSION_HOURS", "5.7")
)

BASE_URL = os.getenv(
    "BINANCE_BASE_URL",
    "https://data-api.binance.vision"
)

BTC_SYMBOL = "BTCUSDT"


# =====================================================
# STRATEGY CONFIGURATION
# =====================================================

SUPERTREND_ENABLED = True

SUPERTREND_PERIOD = 10

SUPERTREND_MULTIPLIER = 3.0

DONCHIAN_ENABLED = True

DONCHIAN_PERIOD = 20


# =====================================================
# PROFIT SHIELD
# =====================================================

PROFIT_SHIELD_ENABLED = True

TRAILING_ACTIVATION = 0.01

TRAILING_DISTANCE = 0.0075

PROFIT_LOCK_LEVELS = [

    (0.010, 0.0025),

    (0.015, 0.0060),

    (0.020, 0.0100),

    (0.025, 0.0150)

]


# =====================================================
# MARKET PROTECTION
# =====================================================

BTC_PROTECTION_ENABLED = True

PROFIT_WEAKNESS_EXIT_ENABLED = True

CONTINUOUS_LOSS_SECONDS = 600


# =====================================================
# TIME
# =====================================================

def now():

    return datetime.now(
        timezone.utc
    ).isoformat(timespec="seconds")


# =====================================================
# API REQUEST
# =====================================================

def request_json(url):

    req = urllib.request.Request(

        url,

        headers={
            "User-Agent": "PaperTradingBot/5.0"
        }

    )

    with urllib.request.urlopen(
        req,
        timeout=20
    ) as response:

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

        "market_watchlist": [],

        "strategy_stats": {

            "supertrend": {
                "trades": 0,
                "realised_pnl_inr": 0.0
            },

            "donchian": {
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

    if any(
        p.get("side") != "LONG"
        for p in state["positions"]
    ):

        raise RuntimeError(
            "Legacy SHORT position detected. "
            "Check old paper positions first."
        )

    for strategy in (
        "supertrend",
        "donchian"
    ):

        state["strategy_stats"].setdefault(

            strategy,

            {
                "trades": 0,
                "realised_pnl_inr": 0.0
            }

        )

    for position in state["positions"]:

        position.setdefault("loss_since_ts", None)

        position.setdefault(
            "best_price_inr",
            position.get("entry_price_inr", 0)
        )

        position.setdefault(
            "profit_shield_active",
            False
        )

        position.setdefault(
            "locked_profit_pct",
            0
        )

    return state


# =====================================================
# EQUITY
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
# SAVE DASHBOARD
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

        state.get(
            "peak_equity_inr",
            INITIAL_BALANCE_INR
        ),

        equity

    )

    state["updated_at"] = now()

    state["bot_status"] = status

    state["account"] = {

        "initial_balance_inr": INITIAL_BALANCE_INR,

        "cash_inr": round(
            state["cash_inr"], 2
        ),

        "invested_inr": round(
            invested, 2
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

        "strategy": "SuperTrend + Donchian",

        "supertrend": SUPERTREND_ENABLED,

        "supertrend_period": SUPERTREND_PERIOD,

        "supertrend_multiplier": SUPERTREND_MULTIPLIER,

        "donchian": DONCHIAN_ENABLED,

        "donchian_period": DONCHIAN_PERIOD,

        "max_coins": MAX_COINS,

        "max_open_positions": MAX_OPEN_POSITIONS,

        "profit_shield": PROFIT_SHIELD_ENABLED,

        "btc_market_filter": BTC_PROTECTION_ENABLED,

        "short_strategy": False,

        "portfolio_protection": False,

        "live_trading": False,

        "timeframe": INTERVAL

    }

    state["strategy_summary"] = {

        strategy: {

            "trades": state["strategy_stats"][strategy]["trades"],

            "realised_pnl_inr": round(

                state["strategy_stats"][strategy]["realised_pnl_inr"],
                2

            )

        }

        for strategy in ("supertrend", "donchian")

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

        "limit": 100

    })

    url = (
        BASE_URL
        + "/api/v3/klines?"
        + params
    )

    rows = request_json(url)

    # Incomplete candle removed.

    if len(rows) > 2:

        rows = rows[:-1]

    return rows


# =====================================================
# ATR
# =====================================================

def calculate_atr(rows, period=10):

    if len(rows) < period + 2:

        return None

    true_ranges = []

    for i in range(1, len(rows)):

        high = float(rows[i][2])

        low = float(rows[i][3])

        previous_close = float(
            rows[i - 1][4]
        )

        tr = max(

            high - low,

            abs(high - previous_close),

            abs(low - previous_close)

        )

        true_ranges.append(tr)

    atr = sum(
        true_ranges[:period]
    ) / period

    for tr in true_ranges[period:]:

        atr = (
            atr * (period - 1) + tr
        ) / period

    return atr


# =====================================================
# SUPERTREND
# =====================================================

def calculate_supertrend(
    rows,
    period=10,
    multiplier=3.0
):

    if len(rows) < period + 5:

        return None

    atr = calculate_atr(
        rows,
        period
    )

    if atr is None:

        return None

    closes = [
        float(row[4])
        for row in rows
    ]

    upper_bands = []

    lower_bands = []

    trends = []

    final_upper = None

    final_lower = None

    trend = True

    for i in range(len(rows)):

        high = float(rows[i][2])

        low = float(rows[i][3])

        close = float(rows[i][4])

        if i < period:

            upper_bands.append(None)

            lower_bands.append(None)

            trends.append(True)

            continue

        local_atr = calculate_atr(
            rows[:i + 1],
            period
        )

        if local_atr is None:
            continue

        midpoint = (high + low) / 2

        basic_upper = (
            midpoint + multiplier * local_atr
        )

        basic_lower = (
            midpoint - multiplier * local_atr
        )

        if final_upper is None:

            final_upper = basic_upper

            final_lower = basic_lower

        else:

            previous_close = closes[i - 1]

            if (
                basic_upper < final_upper
                or previous_close > final_upper
            ):

                final_upper = basic_upper

            if (
                basic_lower > final_lower
                or previous_close < final_lower
            ):

                final_lower = basic_lower

        previous_trend = trend

        if trend:

            if close < final_lower:

                trend = False

        else:

            if close > final_upper:

                trend = True

        upper_bands.append(final_upper)

        lower_bands.append(final_lower)

        trends.append(trend)

    return {

        "bullish": trend,

        "previous_bullish": (
            trends[-2]
            if len(trends) >= 2
            else trend
        ),

        "upper": final_upper,

        "lower": final_lower,

        "atr": atr

    }


# =====================================================
# DONCHIAN CHANNEL
# =====================================================

def calculate_donchian(rows, period=20):

    if len(rows) < period + 2:

        return None

    highs = [

        float(row[2])

        for row in rows

    ]

    lows = [

        float(row[3])

        for row in rows

    ]

    current_high = max(
        highs[-period - 1:-1]
    )

    current_low = min(
        lows[-period - 1:-1]
    )

    previous_high = max(
        highs[-period - 2:-2]
    )

    previous_low = min(
        lows[-period - 2:-2]
    )

    close = float(rows[-1][4])

    previous_close = float(rows[-2][4])

    breakout = (

        close > current_high

        and previous_close <= previous_high

    )

    breakdown = (

        close < current_low

    )

    return {

        "upper": current_high,

        "lower": current_low,

        "breakout": breakout,

        "breakdown": breakdown

    }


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
# MARKET INDICATORS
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

    average_volume = sum(
        volumes[-21:-1]
    ) / 20

    volume_confirmed = (
        volumes[-1] > average_volume
    )

    supertrend = calculate_supertrend(

        rows,

        SUPERTREND_PERIOD,

        SUPERTREND_MULTIPLIER

    )

    donchian = calculate_donchian(

        rows,

        DONCHIAN_PERIOD

    )

    if not supertrend or not donchian:

        return None

    return {

        "price": price,

        "previous_price": previous_price,

        "ema9": ema9,

        "ema21": ema21,

        "ema21_up": (
            ema21 > previous_ema21
        ),

        "volume_confirmed": volume_confirmed,

        "supertrend": supertrend,

        "donchian": donchian

    }


# =====================================================
# BTC MARKET FILTER
# =====================================================

def btc_market_is_bearish(m):

    if not m:

        return True

    return (

        m["ema9"] < m["ema21"]

        and not m["ema21_up"]

        and not m["supertrend"]["bullish"]

    )


# =====================================================
# STRATEGY SIGNALS
# =====================================================

def get_strategy_signals(m):

    signals = []

    if SUPERTREND_ENABLED:

        supertrend = m["supertrend"]

        supertrend_signal = (

            supertrend["bullish"]

            and not supertrend["previous_bullish"]

            and m["volume_confirmed"]

        )

        if supertrend_signal:

            signals.append("supertrend")

    if DONCHIAN_ENABLED:

        donchian = m["donchian"]

        donchian_signal = (

            donchian["breakout"]

            and m["volume_confirmed"]

        )

        if donchian_signal:

            signals.append("donchian")

    return signals


# =====================================================
# WATCHLIST
# =====================================================

def update_market_watchlist(
    state,
    symbols,
    metrics
):

    bullish = []

    bearish = []

    for symbol in symbols:

        m = metrics.get(symbol)

        if not m:
            continue

        item = {

            "symbol": symbol,

            "price_inr": round(
                m["price"] * USDT_INR,
                4
            ),

            "supertrend": (
                "BULLISH"
                if m["supertrend"]["bullish"]
                else "BEARISH"
            ),

            "volume_confirmed": (
                m["volume_confirmed"]
            )

        }

        if m["supertrend"]["bullish"]:

            item["trend"] = "BULLISH"

            bullish.append(item)

        else:

            item["trend"] = "BEARISH"

            bearish.append(item)

    state["market_watchlist"] = (
        bullish[:5] + bearish[:5]
    )


# =====================================================
# OPEN POSITION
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

        "loss_since_ts": None,

        "unrealised_pnl_inr": (
            -price * quantity * FEE_RATE
        )

    }

    state["positions"].append(position)

    print(

        "LONG ENTRY:",

        strategy.upper(),

        symbol,

        round(price, 4)

    )


# =====================================================
# UPDATE POSITION
# =====================================================

def update_position(position, price):

    entry = position["entry_price_inr"]

    qty = position["qty"]

    position["current_price_inr"] = price

    gross_pnl = (
        price - entry
    ) * qty

    exit_fee = (
        price * qty * FEE_RATE
    )

    entry_fee = position.get(
        "entry_fee_inr", 0
    )

    net_pnl = (
        gross_pnl - entry_fee - exit_fee
    )

    position["unrealised_pnl_inr"] = (
        gross_pnl - exit_fee
    )

    # CONTINUOUS LOSS TIMER

    if net_pnl < 0:

        if not position.get("loss_since_ts"):

            position["loss_since_ts"] = time.time()

        if (

            time.time()
            - position["loss_since_ts"]

        ) >= CONTINUOUS_LOSS_SECONDS:

            return "Continuous Loss Exit"

    else:

        position["loss_since_ts"] = None

    # BEST PRICE

    position["best_price_inr"] = max(

        position["best_price_inr"],

        price

    )

    best_price = position["best_price_inr"]

    best_gain = (
        best_price / entry
    ) - 1

    stop = position["stop_loss_price_inr"]

    # PROFIT SHIELD

    if PROFIT_SHIELD_ENABLED:

        if best_gain >= TRAILING_ACTIVATION:

            position["profit_shield_active"] = True

            trailing_stop = (

                best_price

                * (1 - TRAILING_DISTANCE)

            )

            stop = max(
                stop,
                trailing_stop
            )

            for activation, net_lock in PROFIT_LOCK_LEVELS:

                if best_gain >= activation:

                    gross_lock = (

                        net_lock + 2 * FEE_RATE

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

    # STOP LOSS

    if price <= stop:

        if position["profit_shield_active"]:

            return "Profit Shield Trailing Stop"

        return "Stop Loss"

    # TAKE PROFIT

    if price >= position["target_price_inr"]:

        return "Take Profit"

    return None


# =====================================================
# STRATEGY EXIT
# =====================================================

def check_strategy_exit(
    position,
    m
):

    if not m:

        return None

    strategy = position["strategy"]

    if strategy == "supertrend":

        if not m["supertrend"]["bullish"]:

            return "SuperTrend Bearish Exit"

    elif strategy == "donchian":

        if m["donchian"]["breakdown"]:

            return "Donchian Channel Breakdown"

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

    entry_fee = position.get(
        "entry_fee_inr", 0
    )

    net_pnl = (
        gross_pnl
        - entry_fee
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

    stats = state["strategy_stats"].setdefault(

        strategy,

        {
            "trades": 0,
            "realised_pnl_inr": 0.0
        }

    )

    stats["trades"] += 1

    stats["realised_pnl_inr"] += net_pnl

    state["trades"].append({

        "time": now(),

        "symbol": position["symbol"],

        "strategy": strategy,

        "side": "SELL",

        "entry_price_inr": entry,

        "exit_price_inr": price,

        "gross_pnl_inr": round(
            gross_pnl, 4
        ),

        "net_pnl_inr": round(
            net_pnl, 4
        ),

        "fees_inr": round(
            entry_fee + exit_fee,
            4
        ),

        "reason": reason

    })

    state["trades"] = state["trades"][-200:]

    state["positions"].remove(position)

    print(

        "POSITION CLOSED:",

        position["symbol"],

        strategy.upper(),

        reason,

        "NET PNL:",

        round(net_pnl, 2)

    )


# =====================================================
# BTC WEAKNESS PROTECTION
# =====================================================

def check_weak_positions(
    state,
    metrics,
    btc_bearish,
    prices
):

    if not BTC_PROTECTION_ENABLED:

        return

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

        coin_weak = (

            m["ema9"] < m["ema21"]

            and not m["ema21_up"]

            and not m["supertrend"]["bullish"]

        )

        if coin_weak:

            close_position(

                state,

                position,

                price,

                "BTC Crash Protection"

            )


# =====================================================
# PROFIT BOOKING
# =====================================================

def check_profit_weak_positions(
    state,
    metrics,
    prices
):

    if not PROFIT_WEAKNESS_EXIT_ENABLED:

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

        entry = position["entry_price_inr"]

        qty = position["qty"]

        gross_pnl = (
            price - entry
        ) * qty

        exit_fee = (
            price * qty * FEE_RATE
        )

        entry_fee = position.get(
            "entry_fee_inr", 0
        )

        net_pnl = (
            gross_pnl - entry_fee - exit_fee
        )

        if net_pnl <= 0:

            continue

        coin_weak = (

            m["ema9"] < m["ema21"]

            and not m["ema21_up"]

            and not m["supertrend"]["bullish"]

        )

        if coin_weak:

            close_position(

                state,

                position,

                price,

                "Profit Booking - Weak Trend"

            )


# =====================================================
# MAIN BOT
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

    print("------------------------------------")

    print("SUPER TREND + DONCHIAN PAPER BOT")

    print("------------------------------------")

    print("SuperTrend: ON")

    print("SuperTrend Period: 10")

    print("SuperTrend Multiplier: 3")

    print("Donchian: ON")

    print("Donchian Period: 20")

    print("Momentum: OFF")

    print("Reversal: OFF")

    print("Shorting: OFF")

    print("LONG Only: ON")

    print("Profit Shield: ON")

    print("BTC Protection: ON")

    print("Portfolio Protection: OFF")

    print("Live Trading: DISABLED")

    print("------------------------------------")

    while datetime.now(timezone.utc) < deadline:

        try:

            print("Scanning market...")

            symbols = get_market_symbols()

            prices = {}

            metrics = {}

            # SCAN COINS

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

            # BTC TREND

            btc_metrics = metrics.get(
                BTC_SYMBOL
            )

            btc_bearish = True

            if btc_metrics is not None:

                btc_bearish = btc_market_is_bearish(
                    btc_metrics
                )

                print(

                    "BTC TREND:",

                    "BEARISH"
                    if btc_bearish
                    else "NOT BEARISH"

                )

            else:

                print(
                    "BTC DATA UNAVAILABLE"
                )

            # UPDATE OPEN POSITIONS

            for position in list(state["positions"]):

                symbol = position["symbol"]

                price = prices.get(symbol)

                m = metrics.get(symbol)

                if price is None:

                    continue

                # General protection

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

                    continue

                # Strategy-specific exit

                reason = check_strategy_exit(
                    position,
                    m
                )

                if reason:

                    close_position(

                        state,

                        position,

                        price,

                        reason

                    )

            # BTC PROTECTION

            check_weak_positions(

                state,

                metrics,

                btc_bearish,

                prices

            )

            # PROFIT BOOKING

            check_profit_weak_positions(

                state,

                metrics,

                prices

            )

            # WATCHLIST

            update_market_watchlist(

                state,

                symbols,

                metrics

            )

            # NEW ENTRIES

            can_open = (

                not BTC_PROTECTION_ENABLED

                or (

                    btc_metrics is not None

                    and not btc_bearish

                )

            )

            if can_open:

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

                    signals = get_strategy_signals(m)

                    if not signals:

                        continue

                    # One coin, one position.
                    # SuperTrend gets priority.

                    strategy = signals[0]

                    open_position(

                        state,

                        symbol,

                        strategy,

                        m["price"] * USDT_INR

                    )

            else:

                print(
                    "NEW ENTRIES PAUSED - BTC FILTER"
                )

            # DASHBOARD UPDATE

            state["last_scan"] = now()

            state["session_status"] = "RUNNING"

            save_state(
                state,
                "RUNNING"
            )

            print("------------------------------------")

            print(
                "Open Positions:",
                len(state["positions"])
            )

            print(
                "Equity:",
                round(calculate_equity(state), 2)
            )

            print(
                "Realised PNL:",
                round(state["realised_pnl_inr"], 2)
            )

            print(
                "SuperTrend PNL:",
                round(
                    state["strategy_stats"]["supertrend"]["realised_pnl_inr"],
                    2
                )
            )

            print(
                "Donchian PNL:",
                round(
                    state["strategy_stats"]["donchian"]["realised_pnl_inr"],
                    2
                )
            )

            print("------------------------------------")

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

    # SESSION END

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

                price = (
                    m["price"] * USDT_INR
                )

            else:

                price = position["current_price_inr"]

        except Exception:

            price = position["current_price_inr"]

        close_position(

            state,

            position,

            price,

            "Session End - Square Off"

        )

    state["session_status"] = "COMPLETED"

    save_state(
        state,
        "STOPPED"
    )

    print("------------------------------------")

    print("PAPER TRADING SESSION COMPLETED")

    print("ALL POSITIONS CLOSED")

    print("------------------------------------")


# =====================================================
# START
# =====================================================

if __name__ == "__main__":

    main()