import json
import os
import time
import urllib.request
import urllib.parse

from pathlib import Path
from datetime import datetime, timezone, timedelta


# =====================================================
# CONFIGURATION - LONG-ONLY PAPER TRADING
# =====================================================

DATA_FILE = Path("data/trading_data.json")
INTERVAL = "5m"

MAX_COINS = int(os.getenv("MAX_COINS", "100"))
MAX_OPEN_POSITIONS = int(os.getenv("MAX_OPEN_POSITIONS", "3"))

INITIAL_BALANCE_INR = float(os.getenv("INITIAL_BALANCE_INR", "10000"))
USDT_INR = float(os.getenv("USDT_INR", "90"))
FEE_RATE = float(os.getenv("FEE_RATE", "0.001"))
POSITION_FRACTION = float(os.getenv("POSITION_FRACTION", "0.30"))

CHECK_INTERVAL = int(os.getenv("CHECK_INTERVAL", "60"))
SESSION_HOURS = float(os.getenv("SESSION_HOURS", "5.7"))

BASE_URL = os.getenv(
    "BINANCE_BASE_URL",
    "https://data-api.binance.vision"
).rstrip("/")

BTC_SYMBOL = "BTCUSDT"

# Entry filters / risk
STOP_LOSS_PCT = 0.015
TAKE_PROFIT_PCT = 0.03
MIN_POSITION_INR = 100
ENTRY_COOLDOWN_MINUTES = 20

# Strategy switches
SUPERTREND_ENABLED = True
SUPERTREND_PERIOD = 10
SUPERTREND_MULTIPLIER = 3.0

DONCHIAN_ENABLED = True
DONCHIAN_PERIOD = 20

MOMENTUM_ENABLED = True
REVERSAL_ENABLED = False
SHORTING_ENABLED = False

# Momentum confirmation
MOMENTUM_RSI_MIN = 52
MOMENTUM_RSI_MAX = 70

# Profit Shield
PROFIT_SHIELD_ENABLED = True
TRAILING_ACTIVATION = 0.01
TRAILING_DISTANCE = 0.0075
PROFIT_LOCK_LEVELS = [
    (0.010, 0.0025),
    (0.015, 0.0060),
    (0.020, 0.0100),
    (0.025, 0.0150),
]

# BTC protection
BTC_PROTECTION_ENABLED = True
PROFIT_WEAKNESS_EXIT_ENABLED = True
CONTINUOUS_LOSS_SECONDS = 600


# =====================================================
# TIME / API
# =====================================================

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def request_json(url):
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "LongOnlyPaperBot/2.0"}
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))


def get_market_symbols():
    data = request_json(BASE_URL + "/api/v3/ticker/24hr")

    excluded = {
        "USDCUSDT", "FDUSDUSDT", "TUSDUSDT", "USDPUSDT",
        "DAIUSDT", "EURUSDT", "BTTCUSDT"
    }

    coins = []
    for item in data:
        symbol = item.get("symbol", "")

        if not symbol.endswith("USDT") or symbol in excluded:
            continue

        if symbol.startswith(("UP", "DOWN", "BULL", "BEAR")):
            continue

        try:
            quote_volume = float(item.get("quoteVolume", 0))
        except (TypeError, ValueError):
            continue

        if quote_volume < 1_000_000:
            continue

        coins.append((symbol, quote_volume))

    coins.sort(key=lambda item: item[1], reverse=True)
    symbols = [symbol for symbol, _ in coins[:MAX_COINS]]

    if BTC_SYMBOL not in symbols:
        symbols.append(BTC_SYMBOL)

    return symbols


def get_candles(symbol):
    params = urllib.parse.urlencode({
        "symbol": symbol,
        "interval": INTERVAL,
        "limit": 100
    })
    rows = request_json(
        BASE_URL + "/api/v3/klines?" + params
    )

    # Binance's final kline is still forming. Indicators use closed candles only.
    if len(rows) > 1:
        rows = rows[:-1]

    return rows


def get_live_prices(symbols):
    """Fetch current ticker prices separately from closed-candle indicators."""
    raw = request_json(BASE_URL + "/api/v3/ticker/price")

    wanted = set(symbols)
    prices = {}

    if isinstance(raw, list):
        for item in raw:
            symbol = item.get("symbol")
            if symbol in wanted:
                try:
                    prices[symbol] = float(item["price"])
                except (KeyError, TypeError, ValueError):
                    pass

    return prices


# =====================================================
# STATE
# =====================================================

def default_strategy_stats():
    return {
        "supertrend": {"trades": 0, "realised_pnl_inr": 0.0},
        "donchian": {"trades": 0, "realised_pnl_inr": 0.0},
        "momentum": {"trades": 0, "realised_pnl_inr": 0.0},
    }


def default_state():
    return {
        "cash_inr": INITIAL_BALANCE_INR,
        "realised_pnl_inr": 0.0,
        "total_fees_inr": 0.0,
        "positions": [],
        "trades": [],
        "peak_equity_inr": INITIAL_BALANCE_INR,
        "market_watchlist": [],
        "strategy_stats": default_strategy_stats(),
        "last_entry_times": {},
        "session_start": now(),
        "session_status": "RUNNING",
    }


def load_state():
    if not DATA_FILE.exists():
        return default_state()

    state = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    defaults = default_state()

    for key, value in defaults.items():
        state.setdefault(key, value)

    if any(p.get("side", "LONG") != "LONG" for p in state["positions"]):
        raise RuntimeError(
            "Legacy SHORT position found. Resolve old paper positions "
            "before starting this LONG-only bot."
        )

    if not isinstance(state.get("strategy_stats"), dict):
        state["strategy_stats"] = {}

    for name, default in default_strategy_stats().items():
        state["strategy_stats"].setdefault(name, default.copy())
        state["strategy_stats"][name].setdefault("trades", 0)
        state["strategy_stats"][name].setdefault("realised_pnl_inr", 0.0)

    for position in state["positions"]:
        position.setdefault("side", "LONG")
        position.setdefault("loss_since_ts", None)
        position.setdefault(
            "best_price_inr",
            position.get("entry_price_inr", 0.0)
        )
        position.setdefault("profit_shield_active", False)
        position.setdefault("locked_profit_pct", 0.0)
        position.setdefault(
            "trailing_stop_inr",
            position.get("stop_loss_price_inr", 0.0)
        )

    return state


# =====================================================
# EQUITY / DASHBOARD DATA
# =====================================================

def calculate_equity(state):
    invested = sum(p.get("margin_inr", 0.0) for p in state["positions"])
    unrealised = sum(
        p.get("unrealised_pnl_inr", 0.0) for p in state["positions"]
    )
    return state["cash_inr"] + invested + unrealised


def save_state(state, status="RUNNING"):
    invested = sum(p.get("margin_inr", 0.0) for p in state["positions"])
    unrealised = sum(
        p.get("unrealised_pnl_inr", 0.0) for p in state["positions"]
    )
    equity = state["cash_inr"] + invested + unrealised

    state["peak_equity_inr"] = max(
        float(state.get("peak_equity_inr", INITIAL_BALANCE_INR)),
        equity
    )

    state["updated_at"] = now()
    state["bot_status"] = status

    state["account"] = {
        "initial_balance_inr": INITIAL_BALANCE_INR,
        "cash_inr": round(state["cash_inr"], 2),
        "invested_inr": round(invested, 2),
        "equity_inr": round(equity, 2),
        "realised_pnl_inr": round(state["realised_pnl_inr"], 2),
        "unrealised_pnl_inr": round(unrealised, 2),
        "total_pnl_inr": round(equity - INITIAL_BALANCE_INR, 2),
        "total_fees_inr": round(state["total_fees_inr"], 2),
        "peak_equity_inr": round(state["peak_equity_inr"], 2),
    }

    state["config"] = {
        "strategy": "SuperTrend + Donchian + Momentum",
        "supertrend": SUPERTREND_ENABLED,
        "supertrend_period": SUPERTREND_PERIOD,
        "supertrend_multiplier": SUPERTREND_MULTIPLIER,
        "donchian": DONCHIAN_ENABLED,
        "donchian_period": DONCHIAN_PERIOD,
        "momentum": MOMENTUM_ENABLED,
        "reversal": REVERSAL_ENABLED,
        "max_coins": MAX_COINS,
        "max_open_positions": MAX_OPEN_POSITIONS,
        "profit_shield": PROFIT_SHIELD_ENABLED,
        "btc_market_filter": BTC_PROTECTION_ENABLED,
        "short_strategy": SHORTING_ENABLED,
        "long_only": True,
        "portfolio_protection": False,
        "live_trading": False,
        "timeframe": INTERVAL,
    }

    state["strategy_summary"] = {
        name: {
            "trades": state["strategy_stats"][name]["trades"],
            "realised_pnl_inr": round(
                state["strategy_stats"][name]["realised_pnl_inr"], 2
            ),
        }
        for name in ("supertrend", "donchian", "momentum")
    }

    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp_file = DATA_FILE.with_suffix(".tmp")
    temp_file.write_text(
        json.dumps(state, indent=2),
        encoding="utf-8"
    )
    temp_file.replace(DATA_FILE)


# =====================================================
# INDICATORS
# =====================================================

def ema_series(values, period):
    if not values:
        return []

    alpha = 2.0 / (period + 1.0)
    result = [float(values[0])]

    for value in values[1:]:
        result.append(
            float(value) * alpha + result[-1] * (1.0 - alpha)
        )

    return result


def calculate_rsi(closes, period=14):
    if len(closes) < period + 1:
        return None

    gains = []
    losses = []

    for i in range(1, len(closes)):
        change = closes[i] - closes[i - 1]
        gains.append(max(change, 0.0))
        losses.append(max(-change, 0.0))

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    for i in range(period, len(gains)):
        avg_gain = ((avg_gain * (period - 1)) + gains[i]) / period
        avg_loss = ((avg_loss * (period - 1)) + losses[i]) / period

    if avg_loss == 0:
        return 100.0

    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def calculate_macd(closes):
    if len(closes) < 35:
        return None

    ema12 = ema_series(closes, 12)
    ema26 = ema_series(closes, 26)
    macd_line = [a - b for a, b in zip(ema12, ema26)]
    signal_line = ema_series(macd_line, 9)

    return {
        "line": macd_line[-1],
        "signal": signal_line[-1],
        "bullish": macd_line[-1] > signal_line[-1],
        "previous_bullish": (
            macd_line[-2] > signal_line[-2]
            if len(macd_line) >= 2 else False
        ),
    }


def calculate_atr_series(rows, period=10):
    if len(rows) < period + 1:
        return []

    true_ranges = [None]

    for i in range(1, len(rows)):
        high = float(rows[i][2])
        low = float(rows[i][3])
        previous_close = float(rows[i - 1][4])

        true_ranges.append(max(
            high - low,
            abs(high - previous_close),
            abs(low - previous_close)
        ))

    atrs = [None] * len(rows)
    seed = sum(true_ranges[1:period + 1]) / period
    atrs[period] = seed
    previous_atr = seed

    for i in range(period + 1, len(rows)):
        previous_atr = (
            previous_atr * (period - 1) + true_ranges[i]
        ) / period
        atrs[i] = previous_atr

    return atrs


def calculate_supertrend(rows, period=10, multiplier=3.0):
    atrs = calculate_atr_series(rows, period)

    if not atrs or atrs[-1] is None:
        return None

    final_upper = None
    final_lower = None
    trend = True
    trend_history = []

    for i in range(period, len(rows)):
        atr = atrs[i]
        if atr is None:
            trend_history.append(trend)
            continue

        high = float(rows[i][2])
        low = float(rows[i][3])
        close = float(rows[i][4])
        midpoint = (high + low) / 2.0

        basic_upper = midpoint + multiplier * atr
        basic_lower = midpoint - multiplier * atr

        if final_upper is None:
            final_upper = basic_upper
            final_lower = basic_lower
        else:
            previous_close = float(rows[i - 1][4])
            old_upper = final_upper
            old_lower = final_lower

            final_upper = (
                basic_upper
                if basic_upper < old_upper or previous_close > old_upper
                else old_upper
            )
            final_lower = (
                basic_lower
                if basic_lower > old_lower or previous_close < old_lower
                else old_lower
            )

        if trend and close < final_lower:
            trend = False
        elif not trend and close > final_upper:
            trend = True

        trend_history.append(trend)

    previous_trend = (
        trend_history[-2] if len(trend_history) >= 2 else trend
    )

    return {
        "bullish": trend,
        "previous_bullish": previous_trend,
        "upper": final_upper,
        "lower": final_lower,
        "atr": atrs[-1],
    }


def calculate_donchian(rows, period=20):
    if len(rows) < period + 2:
        return None

    highs = [float(row[2]) for row in rows]
    lows = [float(row[3]) for row in rows]
    closes = [float(row[4]) for row in rows]

    # Compare the latest closed candle with the preceding channel.
    upper = max(highs[-period - 1:-1])
    lower = min(lows[-period - 1:-1])
    previous_upper = max(highs[-period - 2:-2])

    breakout = (
        closes[-1] > upper
        and closes[-2] <= previous_upper
    )

    return {
        "upper": upper,
        "lower": lower,
        "breakout": breakout,
        "breakdown": closes[-1] < lower,
    }


def calculate_indicators(rows):
    if len(rows) < 50:
        return None

    closes = [float(row[4]) for row in rows]
    volumes = [float(row[5]) for row in rows]

    ema9_series = ema_series(closes, 9)
    ema21_series = ema_series(closes, 21)

    supertrend = calculate_supertrend(
        rows, SUPERTREND_PERIOD, SUPERTREND_MULTIPLIER
    )
    donchian = calculate_donchian(rows, DONCHIAN_PERIOD)
    rsi = calculate_rsi(closes, 14)
    macd = calculate_macd(closes)

    if not all((supertrend, donchian, rsi is not None, macd)):
        return None

    average_volume = sum(volumes[-21:-1]) / 20.0

    return {
        "price": closes[-1],
        "previous_price": closes[-2],
        "ema9": ema9_series[-1],
        "ema21": ema21_series[-1],
        "ema21_up": ema21_series[-1] > ema21_series[-2],
        "volume_confirmed": volumes[-1] > average_volume,
        "rsi": rsi,
        "macd": macd,
        "supertrend": supertrend,
        "donchian": donchian,
    }


# =====================================================
# MARKET FILTER / STRATEGY SIGNALS
# =====================================================

def btc_market_is_bearish(metrics):
    if metrics is None:
        return True

    return (
        metrics["ema9"] < metrics["ema21"]
        and not metrics["ema21_up"]
        and not metrics["supertrend"]["bullish"]
    )


def get_strategy_signals(metrics):
    signals = []

    if SUPERTREND_ENABLED:
        st = metrics["supertrend"]
        if (
            st["bullish"]
            and not st["previous_bullish"]
            and metrics["volume_confirmed"]
        ):
            signals.append("supertrend")

    if DONCHIAN_ENABLED:
        dc = metrics["donchian"]
        if (
            dc["breakout"]
            and metrics["volume_confirmed"]
            and st_bullish(metrics)
        ):
            signals.append("donchian")

    if MOMENTUM_ENABLED:
        momentum_signal = (
            metrics["ema9"] > metrics["ema21"]
            and metrics["ema21_up"]
            and MOMENTUM_RSI_MIN <= metrics["rsi"] <= MOMENTUM_RSI_MAX
            and metrics["macd"]["bullish"]
            and metrics["volume_confirmed"]
            and metrics["supertrend"]["bullish"]
        )
        if momentum_signal:
            signals.append("momentum")

    return signals


def st_bullish(metrics):
    return metrics["supertrend"]["bullish"]


# =====================================================
# WATCHLIST
# =====================================================

def update_market_watchlist(state, symbols, metrics, live_prices):
    bullish = []
    bearish = []

    for symbol in symbols:
        m = metrics.get(symbol)
        if not m:
            continue

        price = live_prices.get(symbol, m["price"])
        item = {
            "symbol": symbol,
            "price_inr": round(price * USDT_INR, 4),
            "supertrend": (
                "BULLISH" if m["supertrend"]["bullish"] else "BEARISH"
            ),
            "volume_confirmed": m["volume_confirmed"],
        }

        if m["supertrend"]["bullish"]:
            item["trend"] = "BULLISH"
            bullish.append(item)
        else:
            item["trend"] = "BEARISH"
            bearish.append(item)

    state["market_watchlist"] = bullish[:5] + bearish[:5]


# =====================================================
# POSITION OPEN / UPDATE / CLOSE
# =====================================================

def open_position(state, symbol, strategy, price_inr):
    if len(state["positions"]) >= MAX_OPEN_POSITIONS:
        return

    if any(p["symbol"] == symbol for p in state["positions"]):
        return

    last_entry = state["last_entry_times"].get(symbol)
    if last_entry:
        try:
            last_dt = datetime.fromisoformat(last_entry)
            if datetime.now(timezone.utc) - last_dt < timedelta(
                minutes=ENTRY_COOLDOWN_MINUTES
            ):
                return
        except ValueError:
            pass

    budget = min(
        state["cash_inr"],
        INITIAL_BALANCE_INR * POSITION_FRACTION
    )

    if budget < MIN_POSITION_INR:
        return

    entry_fee = budget * FEE_RATE
    margin = budget - entry_fee
    quantity = margin / price_inr

    state["cash_inr"] -= budget
    state["total_fees_inr"] += entry_fee

    state["positions"].append({
        "symbol": symbol,
        "side": "LONG",
        "strategy": strategy,
        "entry_price_inr": price_inr,
        "current_price_inr": price_inr,
        "qty": quantity,
        "margin_inr": margin,
        "entry_fee_inr": entry_fee,
        "target_price_inr": price_inr * (1 + TAKE_PROFIT_PCT),
        "stop_loss_price_inr": price_inr * (1 - STOP_LOSS_PCT),
        "trailing_stop_inr": price_inr * (1 - STOP_LOSS_PCT),
        "best_price_inr": price_inr,
        "profit_shield_active": False,
        "locked_profit_pct": 0.0,
        "loss_since_ts": None,
        "unrealised_pnl_inr": -entry_fee,
    })

    state["last_entry_times"][symbol] = now()

    print(
        "LONG ENTRY:",
        strategy.upper(),
        symbol,
        "PRICE:",
        round(price_inr, 4),
        "BUDGET:",
        round(budget, 2)
    )


def update_position(position, price_inr):
    entry = position["entry_price_inr"]
    qty = position["qty"]

    position["current_price_inr"] = price_inr

    gross_pnl = (price_inr - entry) * qty
    exit_fee = price_inr * qty * FEE_RATE
    entry_fee = position.get("entry_fee_inr", 0.0)

    net_pnl_after_fees = gross_pnl - entry_fee - exit_fee

    # Dashboard unrealised PNL includes estimated exit fee.
    position["unrealised_pnl_inr"] = gross_pnl - exit_fee

    if net_pnl_after_fees < 0:
        if not position.get("loss_since_ts"):
            position["loss_since_ts"] = time.time()

        if time.time() - position["loss_since_ts"] >= CONTINUOUS_LOSS_SECONDS:
            return "Continuous Loss Exit"
    else:
        position["loss_since_ts"] = None

    position["best_price_inr"] = max(
        position.get("best_price_inr", entry),
        price_inr
    )
    best_price = position["best_price_inr"]
    best_gain = (best_price / entry) - 1.0

    stop = position["stop_loss_price_inr"]

    if PROFIT_SHIELD_ENABLED and best_gain >= TRAILING_ACTIVATION:
        position["profit_shield_active"] = True

        stop = max(
            stop,
            best_price * (1 - TRAILING_DISTANCE)
        )

        for activation, net_lock in PROFIT_LOCK_LEVELS:
            if best_gain >= activation:
                # Approximate gross price gain needed to cover both fees
                # and preserve the configured net lock percentage.
                gross_lock = (
                    net_lock + 2 * FEE_RATE
                ) / (1 - FEE_RATE)

                locked_price = entry * (1 + gross_lock)
                stop = max(stop, locked_price)
                position["locked_profit_pct"] = net_lock * 100

    position["trailing_stop_inr"] = stop

    if price_inr <= stop:
        if position["profit_shield_active"]:
            return "Profit Shield Trailing Stop"
        return "Stop Loss"

    if price_inr >= position["target_price_inr"]:
        return "Take Profit"

    return None


def check_strategy_exit(position, metrics):
    if metrics is None:
        return None

    strategy = position.get("strategy")

    if strategy == "supertrend":
        if not metrics["supertrend"]["bullish"]:
            return "SuperTrend Bearish Exit"

    elif strategy == "donchian":
        if metrics["donchian"]["breakdown"]:
            return "Donchian Channel Breakdown"

    elif strategy == "momentum":
        if (
            metrics["ema9"] < metrics["ema21"]
            or not metrics["macd"]["bullish"]
        ):
            return "Momentum Trend Exit"

    return None


def close_position(state, position, price_inr, reason):
    entry = position["entry_price_inr"]
    qty = position["qty"]

    gross_pnl = (price_inr - entry) * qty
    exit_fee = price_inr * qty * FEE_RATE
    entry_fee = position.get("entry_fee_inr", 0.0)

    net_pnl = gross_pnl - entry_fee - exit_fee

    state["cash_inr"] += (
        position["margin_inr"] + gross_pnl - exit_fee
    )

    state["total_fees_inr"] += exit_fee
    state["realised_pnl_inr"] += net_pnl

    strategy = position.get("strategy", "unknown")
    stats = state["strategy_stats"].setdefault(
        strategy,
        {"trades": 0, "realised_pnl_inr": 0.0}
    )
    stats["trades"] += 1
    stats["realised_pnl_inr"] += net_pnl

    state["trades"].append({
        "time": now(),
        "symbol": position["symbol"],
        "strategy": strategy,
        "side": "SELL",
        "entry_price_inr": round(entry, 8),
        "exit_price_inr": round(price_inr, 8),
        "gross_pnl_inr": round(gross_pnl, 4),
        "net_pnl_inr": round(net_pnl, 4),
        "fees_inr": round(entry_fee + exit_fee, 4),
        "reason": reason,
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
# PROTECTION EXITS
# =====================================================

def check_weak_positions(state, metrics, btc_bearish, live_prices):
    if not BTC_PROTECTION_ENABLED or not btc_bearish:
        return

    for position in list(state["positions"]):
        symbol = position["symbol"]
        m = metrics.get(symbol)
        price = live_prices.get(symbol)

        if m is None or price is None:
            continue

        coin_weak = (
            m["ema9"] < m["ema21"]
            and not m["ema21_up"]
            and not m["supertrend"]["bullish"]
        )

        if coin_weak:
            close_position(
                state, position, price * USDT_INR,
                "BTC Crash Protection"
            )


def check_profit_weak_positions(state, metrics, live_prices):
    if not PROFIT_WEAKNESS_EXIT_ENABLED:
        return

    for position in list(state["positions"]):
        symbol = position["symbol"]
        m = metrics.get(symbol)
        price = live_prices.get(symbol)

        if m is None or price is None:
            continue

        price_inr = price * USDT_INR
        gross_pnl = (
            price_inr - position["entry_price_inr"]
        ) * position["qty"]

        exit_fee = price_inr * position["qty"] * FEE_RATE
        entry_fee = position.get("entry_fee_inr", 0.0)
        net_pnl = gross_pnl - entry_fee - exit_fee

        coin_weak = (
            m["ema9"] < m["ema21"]
            and not m["ema21_up"]
            and not m["supertrend"]["bullish"]
        )

        if net_pnl > 0 and coin_weak:
            close_position(
                state, position, price_inr,
                "Profit Booking - Weak Trend"
            )


# =====================================================
# MAIN LOOP
# =====================================================

def main():
    state = load_state()

    start_time = datetime.now(timezone.utc)
    deadline = start_time + timedelta(hours=SESSION_HOURS)

    state["session_start"] = now()
    state["session_status"] = "RUNNING"
    save_state(state)

    print("======================================")
    print("LONG-ONLY PAPER BOT V2")
    print("Starting capital:", INITIAL_BALANCE_INR)
    print("SuperTrend: ON | Period:", SUPERTREND_PERIOD,
          "| Multiplier:", SUPERTREND_MULTIPLIER)
    print("Donchian: ON | Period:", DONCHIAN_PERIOD)
    print("Momentum: ON")
    print("Reversal: OFF")
    print("Shorting: OFF")
    print("LONG Only: ON")
    print("Profit Shield: ON")
    print("BTC Protection: ON")
    print("Portfolio Protection: OFF")
    print("Live Trading: DISABLED")
    print("======================================")

    while datetime.now(timezone.utc) < deadline:
        try:
            print("Scanning market...")

            symbols = get_market_symbols()
            metrics = {}

            # Closed-candle indicators
            for symbol in symbols:
                try:
                    rows = get_candles(symbol)
                    result = calculate_indicators(rows)
                    if result:
                        metrics[symbol] = result
                except Exception as error:
                    print("COIN DATA ERROR:", symbol, str(error)[:120])

            # Live prices are used for entries, stops and exits.
            live_prices = get_live_prices(symbols)

            btc_metrics = metrics.get(BTC_SYMBOL)
            btc_data_available = (
                btc_metrics is not None
                and BTC_SYMBOL in live_prices
            )

            btc_bearish = True
            if btc_data_available:
                btc_bearish = btc_market_is_bearish(btc_metrics)
                print(
                    "BTC TREND:",
                    "BEARISH" if btc_bearish else "NOT BEARISH"
                )
            else:
                print("BTC DATA UNAVAILABLE - NEW ENTRIES BLOCKED")

            # Update / exit open positions using live ticker prices.
            for position in list(state["positions"]):
                symbol = position["symbol"]
                live_price = live_prices.get(symbol)
                m = metrics.get(symbol)

                if live_price is None:
                    print("LIVE PRICE MISSING:", symbol)
                    continue

                price_inr = live_price * USDT_INR

                reason = update_position(position, price_inr)
                if reason:
                    close_position(state, position, price_inr, reason)
                    continue

                reason = check_strategy_exit(position, m)
                if reason:
                    close_position(state, position, price_inr, reason)

            # Protection exits
            check_weak_positions(
                state, metrics, btc_bearish, live_prices
            )
            check_profit_weak_positions(
                state, metrics, live_prices
            )

            # Watchlist
            update_market_watchlist(
                state, symbols, metrics, live_prices
            )

            # New entries: BTC data must exist and market must not be bearish.
            can_open = (
                not BTC_PROTECTION_ENABLED
                or (btc_data_available and not btc_bearish)
            )

            if can_open:
                for symbol, m in metrics.items():
                    if symbol == BTC_SYMBOL:
                        continue

                    if len(state["positions"]) >= MAX_OPEN_POSITIONS:
                        break

                    if symbol not in live_prices:
                        continue

                    if any(
                        p["symbol"] == symbol
                        for p in state["positions"]
                    ):
                        continue

                    signals = get_strategy_signals(m)
                    if not signals:
                        continue

                    # Priority: SuperTrend, then Donchian, then Momentum.
                    strategy_priority = (
                        "supertrend", "donchian", "momentum"
                    )
                    strategy = next(
                        (s for s in strategy_priority if s in signals),
                        None
                    )

                    if strategy:
                        open_position(
                            state,
                            symbol,
                            strategy,
                            live_prices[symbol] * USDT_INR
                        )
            else:
                print("NEW ENTRIES PAUSED - BTC FILTER / DATA")

            state["last_scan"] = now()
            state["session_status"] = "RUNNING"
            save_state(state, "RUNNING")

            print("--------------------------------------")
            print("Open Positions:", len(state["positions"]))
            print("Equity:", round(calculate_equity(state), 2))
            print("Realised PNL:", round(state["realised_pnl_inr"], 2))

            for name in ("supertrend", "donchian", "momentum"):
                stats = state["strategy_stats"][name]
                print(
                    name.upper(),
                    "Trades:", stats["trades"],
                    "PNL:", round(stats["realised_pnl_inr"], 2)
                )

            print("--------------------------------------")

        except Exception as error:
            print("BOT LOOP ERROR:", repr(error))
            save_state(state, "RUNNING")

        time.sleep(max(5, CHECK_INTERVAL))

    # End of session: square off paper positions.
    print("SESSION END - AUTOMATIC PAPER SQUARE OFF")

    for position in list(state["positions"]):
        symbol = position["symbol"]
        price = None

        try:
            live_prices = get_live_prices([symbol])
            if symbol in live_prices:
                price = live_prices[symbol] * USDT_INR
        except Exception as error:
            print("FINAL PRICE ERROR:", symbol, str(error)[:100])

        if price is None:
            price = position.get(
                "current_price_inr",
                position["entry_price_inr"]
            )

        close_position(
            state, position, price, "Session End - Square Off"
        )

    state["session_status"] = "COMPLETED"
    save_state(state, "STOPPED")

    print("PAPER TRADING SESSION COMPLETED")
    print("ALL PAPER POSITIONS CLOSED")


if __name__ == "__main__":
    main()
