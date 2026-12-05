import json
import os
import time
import urllib.request
import urllib.parse

from datetime import datetime, timezone, timedelta
from pathlib import Path

DATA_FILE = Path("data/trading_data.json")

INTERVAL = "5m"

MAX_COINS = 100
MAX_OPEN_POSITIONS = 3

INITIAL_BALANCE_INR = 10000.0
USDT_INR = float(os.getenv("USDT_INR", "90"))

FEE_RATE = 0.001

# =========================================
# RISK MANAGEMENT
# =========================================

STOP_LOSS_PCT = 0.015

TRAILING_ACTIVATION_PCT = 0.01
TRAILING_DISTANCE_PCT = 0.008

PARTIAL_PROFIT_PCT = 0.015
PARTIAL_SELL_FRACTION = 0.50

POSITION_FRACTION = 0.95

# =========================================
# MARKET DIRECTION
# =========================================

BTC_DROP_PCT = 0.02
BTC_LOOKBACK_SECONDS = 300

BTC_RECOVERY_PRICE_TOLERANCE_PCT = 0.005
BTC_RECOVERY_HOLD_SECONDS = 180

BTC_BULLISH_RSI_MIN = 52
BTC_BEARISH_RSI_MIN = 30
BTC_BEARISH_RSI_MAX = 48

MIN_SIGNAL_SCORE = 75

# =========================================
# PORTFOLIO PROTECTION
# =========================================

PORTFOLIO_DRAWDOWN_PCT = 0.008

PORTFOLIO_RECOVERY_HOLD_SECONDS = 180
PORTFOLIO_RECOVERY_BTC_CHANGE_PCT = -0.005

# =========================================
# MONITORING
# =========================================

CHECK_INTERVAL = 60
LIVE_MONITOR_INTERVAL = 1

RUN_DURATION_SECONDS = 5 * 60 * 60 + 55 * 60

API_BASE = os.getenv(
    "BINANCE_BASE_URL",
    "https://data-api.binance.vision"
)

EXCLUDED = {
    "USDCUSDT",
    "FDUSDUSDT",
    "TUSDUSDT",
    "USDPUSDT",
    "DAIUSDT",
    "EURUSDT",
    "BTTCUSDT"
}


def utc_now():
    return datetime.now(timezone.utc).isoformat()


# =========================================
# API
# =========================================

def api_get(path, params=None):

    query = urllib.parse.urlencode(params or {})

    url = f"{API_BASE}{path}"

    if query:
        url += "?" + query

    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Momentum-Paper-Bot/6.0"
        }
    )

    with urllib.request.urlopen(req, timeout=25) as response:
        return json.loads(response.read().decode())


# =========================================
# INDICATORS
# =========================================

def ema(values, period):

    alpha = 2 / (period + 1)
    result = [values[0]]

    for value in values[1:]:
        result.append(
            alpha * value + (1 - alpha) * result[-1]
        )

    return result


def rsi(values, period=14):

    if len(values) <= period:
        return [50.0] * len(values)

    gains = []
    losses = []

    for i in range(1, len(values)):

        change = values[i] - values[i - 1]

        gains.append(max(change, 0))
        losses.append(max(-change, 0))

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    result = [50.0] * period

    for i in range(period, len(gains)):

        avg_gain = (
            avg_gain * (period - 1) + gains[i]
        ) / period

        avg_loss = (
            avg_loss * (period - 1) + losses[i]
        ) / period

        rs = avg_gain / avg_loss if avg_loss else 999999

        result.append(
            100 - (100 / (1 + rs))
        )

    result.append(result[-1] if result else 50.0)

    return result


def macd(values):

    fast = ema(values, 12)
    slow = ema(values, 26)

    line = [
        a - b for a, b in zip(fast, slow)
    ]

    signal = ema(line, 9)

    return line, signal


# =========================================
# LIVE PRICES
# =========================================

def get_live_prices():

    data = api_get("/api/v3/ticker/price")

    prices = {}

    for item in data:

        try:
            prices[item["symbol"]] = float(item["price"])

        except (KeyError, ValueError, TypeError):
            continue

    return prices


# =========================================
# TOP 100 COINS
# =========================================

def get_top_coins():

    data = api_get("/api/v3/ticker/24hr")

    exchange = api_get("/api/v3/exchangeInfo")

    allowed = {

        item["symbol"]

        for item in exchange["symbols"]

        if item.get("status") == "TRADING"
        and item.get("quoteAsset") == "USDT"
        and item.get("isSpotTradingAllowed")

    }

    coins = []

    for item in data:

        symbol = item.get("symbol", "")

        if symbol not in allowed:
            continue

        if symbol in EXCLUDED:
            continue

        if any(
            symbol.startswith(x)
            for x in ("UP", "DOWN", "BULL", "BEAR")
        ):
            continue

        try:
            volume = float(item["quoteVolume"])

        except (KeyError, ValueError, TypeError):
            continue

        if volume < 1_000_000:
            continue

        coins.append({
            "symbol": symbol,
            "volume": volume
        })

    coins.sort(
        key=lambda x: x["volume"],
        reverse=True
    )

    return coins[:MAX_COINS]


# =========================================
# ANALYZE COIN
# =========================================

def analyze_coin(symbol, live_prices):

    klines = api_get(
        "/api/v3/klines",
        {
            "symbol": symbol,
            "interval": INTERVAL,
            "limit": 100
        }
    )

    if len(klines) < 50:
        return None

    closed = klines[:-1]

    closes = [float(x[4]) for x in closed]
    volumes = [float(x[5]) for x in closed]

    if len(closes) < 30:
        return None

    live_price = live_prices.get(symbol)

    if live_price is None or live_price <= 0:
        return None

    fast = ema(closes, 9)
    slow = ema(closes, 21)

    rsi_values = rsi(closes)
    macd_line, macd_signal = macd(closes)

    candle_close = closes[-1]

    momentum_3 = (
        candle_close / closes[-4] - 1
    ) * 100

    momentum_6 = (
        candle_close / closes[-7] - 1
    ) * 100

    volume_avg = sum(volumes[-21:-1]) / 20

    volume_ratio = (
        volumes[-1] / volume_avg
        if volume_avg > 0 else 0
    )

    current_rsi = rsi_values[-1]

    ema_up = (
        fast[-1] > slow[-1]
        and slow[-1] > slow[-4]
    )

    ema_down = (
        fast[-1] < slow[-1]
        and slow[-1] < slow[-4]
    )

    bullish_macd = (
        macd_line[-1] > macd_signal[-1]
    )

    bearish_macd = (
        macd_line[-1] < macd_signal[-1]
    )

    volume_ok = volume_ratio >= 1.2

    bullish = (
        ema_up
        and bullish_macd
        and 52 <= current_rsi <= 70
        and volume_ok
        and momentum_3 > 0
        and momentum_6 > 0
    )

    bearish = (
        ema_down
        and bearish_macd
        and BTC_BEARISH_RSI_MIN <= current_rsi <= BTC_BEARISH_RSI_MAX
        and volume_ok
        and momentum_3 < 0
        and momentum_6 < 0
    )

    weak_trend = (
        fast[-1] < slow[-1]
        or slow[-1] <= slow[-4]
        or macd_line[-1] < macd_signal[-1]
        or current_rsi < 48
    )

    weak_bearish = (
        fast[-1] > slow[-1]
        or slow[-1] >= slow[-4]
        or macd_line[-1] > macd_signal[-1]
        or current_rsi > 52
    )

    score = 0

    if ema_up:
        score += 35

    if bullish_macd:
        score += 20

    if 52 <= current_rsi <= 70:
        score += 15

    if momentum_3 > 0:
        score += min(momentum_3 * 5, 10)

    if momentum_6 > 0:
        score += min(momentum_6 * 3, 10)

    if volume_ok:
        score += 10

    short_score = 0

    if ema_down:
        short_score += 35

    if bearish_macd:
        short_score += 20

    if BTC_BEARISH_RSI_MIN <= current_rsi <= BTC_BEARISH_RSI_MAX:
        short_score += 15

    if momentum_3 < 0:
        short_score += min(abs(momentum_3) * 5, 10)

    if momentum_6 < 0:
        short_score += min(abs(momentum_6) * 3, 10)

    if volume_ok:
        short_score += 10

    return {

        "symbol": symbol,

        "price_usdt": live_price,
        "price_inr": live_price * USDT_INR,

        "candle_close_usdt": candle_close,

        "rsi": round(current_rsi, 3),

        "momentum_3": round(momentum_3, 3),
        "momentum_6": round(momentum_6, 3),

        "volume_ratio": round(volume_ratio, 3),

        "ema9": fast[-1],
        "ema21": slow[-1],

        "ema21_slope_up": slow[-1] > slow[-4],
        "ema21_slope_down": slow[-1] < slow[-4],

        "macd_bullish": bullish_macd,
        "macd_bearish": bearish_macd,

        "volume_confirmed": volume_ok,

        "score": round(score, 2),
        "short_score": round(short_score, 2),

        "bullish": bullish,
        "bearish": bearish,

        "weak_trend": weak_trend,
        "weak_bearish": weak_bearish,

        "candle_id": int(closed[-1][0])

    }


# =========================================
# DEFAULT STATE
# =========================================

def default_state():

    return {

        "initial_balance_inr": INITIAL_BALANCE_INR,
        "cash_inr": INITIAL_BALANCE_INR,

        "btc_qty": 0.0,
        "entry_price_inr": None,
        "entry_fee_inr": 0.0,

        "positions": {},
        "short_positions": {},

        "trades": [],

        "last_processed_candle": None,

        "updated_at": None,

        "status": "Scanning Market",

        "strategy": "Automatic BUY / SHORT Switching",

        "market_mode": "NEUTRAL",

        "symbol": "MULTI",
        "interval": INTERVAL,

        "usdt_inr": USDT_INR,
        "fee_rate": FEE_RATE,

        "equity_high_watermark_inr": INITIAL_BALANCE_INR,

        "btc_price_samples": [],
        "btc_5m_change_pct": 0,

        "btc_guard_trigger_price": None,
        "btc_recovery_since": None,
        "btc_recovery_seconds": 0,

        "trading_halted": False,
        "emergency_square_off": False,
        "square_off_completed": False,

        "square_off_reason": None,

        "btc_protection": "Monitoring",
        "btc_protection_reason": "Monitoring",

        "session_status": "RUNNING"

    }


# =========================================
# LOAD / SAVE
# =========================================

def load_state():

    if not DATA_FILE.exists():
        return default_state()

    state = json.loads(DATA_FILE.read_text())

    defaults = default_state()

    for key, value in defaults.items():
        state.setdefault(key, value)

    state.setdefault("positions", {})
    state.setdefault("short_positions", {})
    state.setdefault("trades", [])

    return state


def save_state(state):

    DATA_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    temp = DATA_FILE.with_suffix(".tmp")

    temp.write_text(
        json.dumps(state, indent=2)
    )

    temp.replace(DATA_FILE)


# =========================================
# PORTFOLIO EQUITY
# =========================================

def portfolio_equity(state):

    long_value = sum(

        float(p.get("qty", 0))
        * float(p.get("current_price_inr", p.get("entry_price_inr", 0)))

        for p in state["positions"].values()

    )

    short_value = sum(

        float(p.get("margin_inr", 0))
        + (
            float(p.get("entry_price_inr", 0))
            - float(p.get("current_price_inr", 0))
        ) * float(p.get("qty", 0))

        for p in state["short_positions"].values()

    )

    return (
        float(state["cash_inr"])
        + long_value
        + short_value
    )


# =========================================
# PORTFOLIO METRICS
# =========================================

def update_portfolio_metrics(state):

    longs = state["positions"]
    shorts = state["short_positions"]

    long_value = sum(
        p["qty"] * p["current_price_inr"]
        for p in longs.values()
    )

    short_margin = sum(
        p["margin_inr"]
        for p in shorts.values()
    )

    long_unrealized = sum(

        (
            p["current_price_inr"]
            - p["entry_price_inr"]
        ) * p["qty"]

        - p.get("entry_fee_inr", 0)

        for p in longs.values()

    )

    short_unrealized = sum(

        (
            p["entry_price_inr"]
            - p["current_price_inr"]
        ) * p["qty"]

        - p.get("entry_fee_inr", 0)
        - p["current_price_inr"] * p["qty"] * FEE_RATE

        for p in shorts.values()

    )

    equity = portfolio_equity(state)

    closed_trades = [

        t for t in state["trades"]

        if t.get("side") in ("SELL", "COVER")

    ]

    wins = sum(
        1 for t in closed_trades
        if float(t.get("pnl_inr", 0)) > 0
    )

    losses = sum(
        1 for t in closed_trades
        if float(t.get("pnl_inr", 0)) <= 0
    )

    realized = sum(
        float(t.get("pnl_inr", 0))
        for t in closed_trades
    )

    fees = sum(
        float(t.get("fee_inr", 0))
        for t in state["trades"]
    )

    btc_position = longs.get("BTCUSDT", {})

    state.update({

        "cash_inr": round(state["cash_inr"], 4),

        "market_value_inr": round(long_value, 4),

        "short_margin_inr": round(short_margin, 4),

        "equity_inr": round(equity, 4),

        "available_balance_inr": round(state["cash_inr"], 4),

        "unrealized_pnl_inr": round(
            long_unrealized + short_unrealized, 4
        ),

        "realized_pnl_inr": round(realized, 4),

        "total_pnl_inr": round(
            equity - state["initial_balance_inr"], 4
        ),

        "total_fees_inr": round(fees, 4),

        "total_trades": len(state["trades"]),

        "completed_trades": len(closed_trades),

        "winning_trades": wins,
        "losing_trades": losses,

        "win_rate": round(
            wins / len(closed_trades) * 100, 2
        ) if closed_trades else 0,

        "open_positions": len(longs) + len(shorts),

        "long_positions_count": len(longs),
        "short_positions_count": len(shorts),

        "btc_qty": btc_position.get("qty", 0),

        "entry_price_inr": btc_position.get("entry_price_inr"),

        "open_position": {

            "side": (
                "BUY" if longs
                else "SHORT" if shorts
                else "NONE"
            ),

            "qty_btc": btc_position.get("qty", 0),

            "entry_price_inr": btc_position.get("entry_price_inr"),

            "market_value_inr": round(long_value, 4)

        },

        "positions": longs,
        "short_positions": shorts,

        "updated_at": utc_now()

    })

    return equity


# =========================================
# BUY ENTRY
# =========================================

def open_position(state, coin):

    positions = state["positions"]

    symbol = coin["symbol"]

    if state.get("trading_halted"):
        return

    if state.get("market_mode") != "BULLISH":
        return

    if len(positions) + len(state["short_positions"]) >= MAX_OPEN_POSITIONS:
        return

    if symbol in positions or symbol in state["short_positions"]:
        return

    equity = portfolio_equity(state)

    spend = min(

        float(state["cash_inr"]),

        equity * POSITION_FRACTION / MAX_OPEN_POSITIONS

    )

    if spend < 100:
        return

    price = float(coin["price_inr"])

    fee = spend * FEE_RATE

    qty = (spend - fee) / price

    if qty <= 0:
        return

    state["cash_inr"] -= spend

    positions[symbol] = {

        "symbol": symbol,
        "side": "BUY",

        "qty": qty,

        "entry_price_inr": price,
        "current_price_inr": price,

        "entry_fee_inr": fee,

        "score": coin["score"],

        "entry_time": utc_now(),

        "highest_price_inr": price,

        "trailing_active": False,
        "trailing_stop_price_inr": None,

        "active_stop_loss_price_inr": price * (1 - STOP_LOSS_PCT),

        "partial_profit_booked": False,

        "partial_target_price_inr": price * (1 + PARTIAL_PROFIT_PCT),

        "initial_stop_loss_price_inr": price * (1 - STOP_LOSS_PCT)

    }

    state["trades"].insert(0, {

        "time": utc_now(),
        "symbol": symbol,

        "side": "BUY",

        "price_inr": price,
        "qty": qty,

        "fee_inr": fee,
        "pnl_inr": 0,

        "reason": "Bullish Momentum Confirmation"

    })

    state["status"] = f"BUY: {symbol}"

    print(
        f"BUY {symbol} @ ₹{price:.6f}",
        flush=True
    )


# =========================================
# LONG SELL
# =========================================

def sell_position_fraction(state, symbol, price, fraction, reason):

    position = state["positions"].get(symbol)

    if not position:
        return False

    fraction = min(max(float(fraction), 0), 1)

    if fraction <= 0:
        return False

    old_qty = float(position["qty"])

    sell_qty = old_qty * fraction

    allocated_entry_fee = (
        float(position.get("entry_fee_inr", 0)) * fraction
    )

    gross = sell_qty * price

    exit_fee = gross * FEE_RATE

    proceeds = gross - exit_fee

    entry_value = sell_qty * float(position["entry_price_inr"])

    pnl = proceeds - entry_value - allocated_entry_fee

    state["cash_inr"] += proceeds

    state["trades"].insert(0, {

        "time": utc_now(),
        "symbol": symbol,

        "side": "SELL",

        "price_inr": price,
        "qty": sell_qty,

        "fee_inr": exit_fee,
        "pnl_inr": pnl,

        "reason": reason,
        "partial": fraction < 0.999999

    })

    remaining_qty = old_qty - sell_qty

    position["qty"] = remaining_qty

    position["entry_fee_inr"] = max(
        0,
        float(position.get("entry_fee_inr", 0)) - allocated_entry_fee
    )

    if remaining_qty <= 1e-12:
        del state["positions"][symbol]

    state["status"] = f"SELL: {symbol} - {reason}"

    print(
        f"SELL {symbol} @ ₹{price:.6f} PNL=₹{pnl:.2f} {reason}",
        flush=True
    )

    return True


def close_position(state, symbol, price, reason):

    return sell_position_fraction(
        state, symbol, price, 1.0, reason
    )


# =========================================
# SHORT ENTRY
# =========================================

def open_short_position(state, coin):

    symbol = coin["symbol"]

    if state.get("trading_halted"):
        return

    if state.get("market_mode") != "BEARISH":
        return

    if len(state["positions"]) + len(state["short_positions"]) >= MAX_OPEN_POSITIONS:
        return

    if symbol in state["positions"] or symbol in state["short_positions"]:
        return

    equity = portfolio_equity(state)

    margin = min(

        float(state["cash_inr"]) / (1 + FEE_RATE),

        equity * POSITION_FRACTION / MAX_OPEN_POSITIONS

    )

    if margin < 100:
        return

    price = float(coin["price_inr"])

    fee = margin * FEE_RATE

    qty = margin / price

    state["cash_inr"] -= margin + fee

    state["short_positions"][symbol] = {

        "symbol": symbol,
        "side": "SHORT",

        "qty": qty,

        "margin_inr": margin,

        "entry_price_inr": price,
        "current_price_inr": price,

        "entry_fee_inr": fee,

        "score": coin["short_score"],

        "entry_time": utc_now(),

        "lowest_price_inr": price,

        "trailing_active": False,
        "trailing_stop_price_inr": None,

        "initial_stop_loss_price_inr": price * (1 + STOP_LOSS_PCT),

        "active_stop_loss_price_inr": price * (1 + STOP_LOSS_PCT),

        "partial_profit_booked": False,

        "partial_target_price_inr": price * (1 - PARTIAL_PROFIT_PCT)

    }

    state["trades"].insert(0, {

        "time": utc_now(),
        "symbol": symbol,

        "side": "SHORT",

        "price_inr": price,
        "qty": qty,

        "fee_inr": fee,
        "pnl_inr": 0,

        "reason": "Bearish Momentum Confirmation"

    })

    state["status"] = f"SHORT: {symbol}"

    print(
        f"SHORT {symbol} @ ₹{price:.6f}",
        flush=True
    )


# =========================================
# SHORT COVER
# =========================================

def cover_short_fraction(state, symbol, price, fraction, reason):

    position = state["short_positions"].get(symbol)

    if not position:
        return False

    fraction = min(max(float(fraction), 0), 1)

    if fraction <= 0:
        return False

    old_qty = float(position["qty"])

    cover_qty = old_qty * fraction

    allocated_margin = float(position["margin_inr"]) * fraction

    allocated_entry_fee = float(position["entry_fee_inr"]) * fraction

    gross_profit = (
        float(position["entry_price_inr"]) - price
    ) * cover_qty

    exit_fee = cover_qty * price * FEE_RATE

    pnl = gross_profit - allocated_entry_fee - exit_fee

    returned_margin = (
        allocated_margin + gross_profit - exit_fee
    )

    state["cash_inr"] += returned_margin

    state["trades"].insert(0, {

        "time": utc_now(),
        "symbol": symbol,

        "side": "COVER",

        "price_inr": price,
        "qty": cover_qty,

        "fee_inr": exit_fee,
        "pnl_inr": pnl,

        "reason": reason,
        "partial": fraction < 0.999999

    })

    remaining_qty = old_qty - cover_qty

    remaining_margin = (
        float(position["margin_inr"]) - allocated_margin
    )

    remaining_fee = (
        float(position["entry_fee_inr"]) - allocated_entry_fee
    )

    if remaining_qty <= 1e-12:

        del state["short_positions"][symbol]

    else:

        position["qty"] = remaining_qty
        position["margin_inr"] = max(0, remaining_margin)
        position["entry_fee_inr"] = max(0, remaining_fee)

    state["status"] = f"COVER: {symbol} - {reason}"

    print(
        f"COVER {symbol} @ ₹{price:.6f} PNL=₹{pnl:.2f} {reason}",
        flush=True
    )

    return True


def close_short_position(state, symbol, price, reason):

    return cover_short_fraction(
        state, symbol, price, 1.0, reason
    )


# =========================================
# SQUARE OFF ALL POSITIONS
# =========================================

def square_off_all(state, live_prices, reason):

    state["emergency_square_off"] = True
    state["trading_halted"] = True

    state["square_off_reason"] = reason

    state["status"] = f"EMERGENCY SQUARE-OFF: {reason}"

    for symbol in list(state["positions"].keys()):

        live_usdt = live_prices.get(symbol)

        if live_usdt is None or live_usdt <= 0:
            continue

        close_position(
            state,
            symbol,
            live_usdt * USDT_INR,
            reason
        )

    for symbol in list(state["short_positions"].keys()):

        live_usdt = live_prices.get(symbol)

        if live_usdt is None or live_usdt <= 0:
            continue

        close_short_position(
            state,
            symbol,
            live_usdt * USDT_INR,
            reason
        )

    all_closed = (
        not state["positions"]
        and not state["short_positions"]
    )

    state["square_off_completed"] = all_closed

    state["session_status"] = (
        "HALTED - ALL POSITIONS CLOSED"
        if all_closed
        else "SQUARE_OFF_PENDING"
    )

    update_portfolio_metrics(state)
    save_state(state)


# =========================================
# BTC MONITOR
# =========================================

def update_btc_guard(state, live_prices):

    btc_usdt = live_prices.get("BTCUSDT")

    if btc_usdt is None or btc_usdt <= 0:
        return False

    now = time.time()

    samples = state.setdefault("btc_price_samples", [])

    samples.append({
        "time": now,
        "price": btc_usdt
    })

    cutoff = now - BTC_LOOKBACK_SECONDS - 30

    samples[:] = [
        x for x in samples
        if x["time"] >= cutoff
    ]

    eligible = [
        x for x in samples
        if x["time"] <= now - BTC_LOOKBACK_SECONDS
    ]

    if not eligible:
        state["btc_protection"] = "Collecting 5-minute baseline"
        return False

    baseline = min(
        eligible,
        key=lambda x: abs(
            (now - x["time"]) - BTC_LOOKBACK_SECONDS
        )
    )

    drop = btc_usdt / baseline["price"] - 1

    state["btc_5m_change_pct"] = round(drop * 100, 4)

    # Portfolio protection recovery
    reason = state.get("square_off_reason")

    if (
        state.get("trading_halted")
        and reason == "Portfolio Drawdown >= 0.8% From Peak"
    ):

        trigger_price = state.get("btc_guard_trigger_price")

        if not trigger_price:
            return False

        price_ok = (
            btc_usdt >= trigger_price *
            (1 - BTC_RECOVERY_PRICE_TOLERANCE_PCT)
        )

        trend_ok = (
            drop >= PORTFOLIO_RECOVERY_BTC_CHANGE_PCT
        )

        positions_closed = (
            not state["positions"]
            and not state["short_positions"]
        )

        if price_ok and trend_ok and positions_closed:

            if not state.get("btc_recovery_since"):
                state["btc_recovery_since"] = now

            duration = now - state["btc_recovery_since"]

            state["btc_recovery_seconds"] = round(duration, 1)

            if duration >= PORTFOLIO_RECOVERY_HOLD_SECONDS:

                state["trading_halted"] = False
                state["emergency_square_off"] = False
                state["square_off_completed"] = True

                state["square_off_reason"] = None
                state["btc_guard_trigger_price"] = None

                state["btc_recovery_since"] = None
                state["btc_recovery_seconds"] = 0

                state["equity_high_watermark_inr"] = portfolio_equity(state)

                state["session_status"] = "RUNNING"

                state["btc_protection"] = "RECOVERED - MONITORING"

                state["status"] = "AUTO RECOVERY - TRADING RESUMED"

                print("PORTFOLIO RECOVERY SUCCESSFUL", flush=True)

        else:

            state["btc_recovery_since"] = None
            state["btc_recovery_seconds"] = 0

        return False

    # BTC crash: close BUY positions, do not globally halt.
    if drop <= -BTC_DROP_PCT:

        state["market_mode"] = "BEARISH"

        state["btc_protection"] = "BEARISH MARKET"

        state["btc_protection_reason"] = (
            f"BTC dropped {abs(drop) * 100:.2f}% in 5 minutes"
        )

        for symbol in list(state["positions"].keys()):

            live = live_prices.get(symbol)

            if live and live > 0:

                close_position(
                    state,
                    symbol,
                    live * USDT_INR,
                    "BTC Market Crash - BUY Exit"
                )

        print(
            "BTC DROP DETECTED - BUY CLOSED, SHORT MODE ENABLED",
            flush=True
        )

        return False

    state["btc_protection"] = "Monitoring"

    state["btc_protection_reason"] = (
        "Watching rolling 5-minute BTC movement"
    )

    return False


# =========================================
# PORTFOLIO DRAWDOWN
# =========================================

def check_portfolio_drawdown(state):

    equity = portfolio_equity(state)

    high = max(
        float(state.get("equity_high_watermark_inr", equity)),
        equity
    )

    state["equity_high_watermark_inr"] = high

    drawdown = equity / high - 1 if high > 0 else 0

    state["portfolio_drawdown_pct"] = round(drawdown * 100, 4)

    state["portfolio_high_watermark_inr"] = round(high, 4)

    return drawdown <= -PORTFOLIO_DRAWDOWN_PCT


# =========================================
# LIVE PRICE + RISK MONITOR
# =========================================

def refresh_live_prices_and_protect(state, live_prices):

    # Update long prices.
    for symbol, position in list(state["positions"].items()):

        live = live_prices.get(symbol)

        if live and live > 0:

            price = live * USDT_INR

            position["current_price_inr"] = price

            position["highest_price_inr"] = max(
                float(position.get("highest_price_inr", price)),
                price
            )

    # Update short prices.
    for symbol, position in list(state["short_positions"].items()):

        live = live_prices.get(symbol)

        if live and live > 0:

            price = live * USDT_INR

            position["current_price_inr"] = price

            position["lowest_price_inr"] = min(
                float(position.get("lowest_price_inr", price)),
                price
            )

    update_btc_guard(state, live_prices)

    # Global portfolio protection.
    drawdown_triggered = check_portfolio_drawdown(state)

    if not state.get("trading_halted") and drawdown_triggered:

        state["btc_guard_trigger_price"] = live_prices.get("BTCUSDT")

        state["btc_recovery_since"] = None
        state["btc_recovery_seconds"] = 0

        square_off_all(
            state,
            live_prices,
            "Portfolio Drawdown >= 0.8% From Peak"
        )

        return

    # Retry pending square-off.
    if state.get("emergency_square_off"):

        if state["positions"] or state["short_positions"]:

            square_off_all(
                state,
                live_prices,
                state.get("square_off_reason") or "Emergency Retry"
            )

        return

    if state.get("trading_halted"):
        update_portfolio_metrics(state)
        save_state(state)
        return

    # =====================================
    # LONG RISK MANAGEMENT
    # =====================================

    for symbol in list(state["positions"].keys()):

        position = state["positions"].get(symbol)

        if not position:
            continue

        price = float(position["current_price_inr"])
        entry = float(position["entry_price_inr"])

        change = price / entry - 1

        if (
            not position.get("partial_profit_booked", False)
            and change >= PARTIAL_PROFIT_PCT
        ):

            did_sell = sell_position_fraction(
                state,
                symbol,
                price,
                PARTIAL_SELL_FRACTION,
                "Partial Profit Booking +1.5%"
            )

            if did_sell and symbol in state["positions"]:
                state["positions"][symbol]["partial_profit_booked"] = True

        if symbol not in state["positions"]:
            continue

        position = state["positions"][symbol]

        highest = float(position["highest_price_inr"])

        if highest >= entry * (1 + TRAILING_ACTIVATION_PCT):

            position["trailing_active"] = True

            trailing_stop = highest * (1 - TRAILING_DISTANCE_PCT)

            position["trailing_stop_price_inr"] = trailing_stop

            position["active_stop_loss_price_inr"] = max(
                entry * (1 - STOP_LOSS_PCT),
                trailing_stop
            )

        else:

            position["active_stop_loss_price_inr"] = (
                entry * (1 - STOP_LOSS_PCT)
            )

        if price <= position["active_stop_loss_price_inr"]:

            reason = (
                "Trailing Stop Loss"
                if position.get("trailing_active")
                else "Initial Stop Loss"
            )

            close_position(state, symbol, price, reason)

    # =====================================
    # SHORT RISK MANAGEMENT
    # =====================================

    for symbol in list(state["short_positions"].keys()):

        position = state["short_positions"].get(symbol)

        if not position:
            continue

        price = float(position["current_price_inr"])
        entry = float(position["entry_price_inr"])

        change = entry / price - 1

        if (
            not position.get("partial_profit_booked", False)
            and change >= PARTIAL_PROFIT_PCT
        ):

            did_cover = cover_short_fraction(
                state,
                symbol,
                price,
                PARTIAL_SELL_FRACTION,
                "SHORT Partial Profit Booking +1.5%"
            )

            if did_cover and symbol in state["short_positions"]:
                state["short_positions"][symbol]["partial_profit_booked"] = True

        if symbol not in state["short_positions"]:
            continue

        position = state["short_positions"][symbol]

        lowest = float(position["lowest_price_inr"])

        if lowest <= entry * (1 - TRAILING_ACTIVATION_PCT):

            position["trailing_active"] = True

            trailing_stop = lowest * (1 + TRAILING_DISTANCE_PCT)

            position["trailing_stop_price_inr"] = trailing_stop

            position["active_stop_loss_price_inr"] = min(
                entry * (1 + STOP_LOSS_PCT),
                trailing_stop
            )

        else:

            position["active_stop_loss_price_inr"] = (
                entry * (1 + STOP_LOSS_PCT)
            )

        if price >= position["active_stop_loss_price_inr"]:

            reason = (
                "SHORT Trailing Stop Loss"
                if position.get("trailing_active")
                else "SHORT Initial Stop Loss"
            )

            close_short_position(state, symbol, price, reason)

    update_portfolio_metrics(state)
    save_state(state)


# =========================================
# 1 SECOND MONITOR
# =========================================

def monitor_live_positions():

    state = load_state()

    try:
        live_prices = get_live_prices()

    except Exception as error:

        print("Live price error:", error, flush=True)

        return

    refresh_live_prices_and_protect(state, live_prices)


# =========================================
# PROCESS MARKET
# =========================================

def process_once():

    state = load_state()

    if state.get("trading_halted"):

        print("Trading HALTED - Protection Active", flush=True)

        return

    print("Scanning top 100 coins...", flush=True)

    live_prices = get_live_prices()

    coins = get_top_coins()

    analyzed = []

    # BTC analysis is required for market direction.
    btc = analyze_coin("BTCUSDT", live_prices)

    if not btc:
        raise ValueError("BTC analysis unavailable")

    # BTC market mode.
    if btc["bullish"] and btc["score"] >= MIN_SIGNAL_SCORE:

        new_mode = "BULLISH"

    elif btc["bearish"] and btc["short_score"] >= MIN_SIGNAL_SCORE:

        new_mode = "BEARISH"

    else:

        new_mode = "NEUTRAL"

    old_mode = state.get("market_mode", "NEUTRAL")

    if new_mode != old_mode:

        print(
            f"MARKET MODE CHANGE: {old_mode} -> {new_mode}",
            flush=True
        )

    state["market_mode"] = new_mode

    # Switch direction: close opposite positions.
    if new_mode == "BEARISH":

        for symbol in list(state["positions"].keys()):

            live = live_prices.get(symbol)

            if live and live > 0:

                close_position(
                    state,
                    symbol,
                    live * USDT_INR,
                    "Market Turned Bearish - BUY Exit"
                )

    elif new_mode == "BULLISH":

        for symbol in list(state["short_positions"].keys()):

            live = live_prices.get(symbol)

            if live and live > 0:

                close_short_position(
                    state,
                    symbol,
                    live * USDT_INR,
                    "Market Turned Bullish - SHORT Exit"
                )

    else:

        # Neutral: no new entries.
        pass

    for coin in coins:

        try:

            result = analyze_coin(
                coin["symbol"],
                live_prices
            )

            if result:
                analyzed.append(result)

        except Exception as error:

            print(
                f"Skipping {coin['symbol']}: {error}",
                flush=True
            )

        time.sleep(0.05)

    if not analyzed:
        raise ValueError("No coins analyzed successfully")

    analyzed.sort(
        key=lambda x: x["score"],
        reverse=True
    )

    state["scanned_coins"] = len(analyzed)

    state["top_momentum_coins"] = analyzed[:10]

    state["btc_market_analysis"] = btc

    latest_candle = max(
        x["candle_id"] for x in analyzed
    )

    new_candle = (
        state.get("last_processed_candle") != latest_candle
    )

    # =====================================
    # EXISTING LONG TREND EXIT
    # =====================================

    for symbol in list(state["positions"].keys()):

        position = state["positions"].get(symbol)

        if not position:
            continue

        coin = next(
            (x for x in analyzed if x["symbol"] == symbol),
            None
        )

        if coin:

            position["score"] = coin["score"]

            if new_candle and coin["weak_trend"]:

                close_position(
                    state,
                    symbol,
                    float(position["current_price_inr"]),
                    "Trend/Momentum Weakness"
                )

    # =====================================
    # SHORT TREND EXIT
    # =====================================

    for symbol in list(state["short_positions"].keys()):

        position = state["short_positions"].get(symbol)

        if not position:
            continue

        coin = next(
            (x for x in analyzed if x["symbol"] == symbol),
            None
        )

        if coin:

            position["score"] = coin["short_score"]

            if new_candle and coin["weak_bearish"]:

                close_short_position(
                    state,
                    symbol,
                    float(position["current_price_inr"]),
                    "Bearish Trend Weakness"
                )

    # =====================================
    # NEW ENTRIES
    # =====================================

    if new_candle and not state.get("trading_halted"):

        if state["market_mode"] == "BULLISH":

            candidates = [
                x for x in analyzed
                if x["bullish"] and x["score"] >= MIN_SIGNAL_SCORE
            ]

            for coin in candidates:

                if len(state["positions"]) + len(state["short_positions"]) >= MAX_OPEN_POSITIONS:
                    break

                open_position(state, coin)

        elif state["market_mode"] == "BEARISH":

            candidates = [
                x for x in analyzed
                if x["bearish"] and x["short_score"] >= MIN_SIGNAL_SCORE
            ]

            candidates.sort(
                key=lambda x: x["short_score"],
                reverse=True
            )

            for coin in candidates:

                if len(state["positions"]) + len(state["short_positions"]) >= MAX_OPEN_POSITIONS:
                    break

                open_short_position(state, coin)

        state["last_processed_candle"] = latest_candle

    update_portfolio_metrics(state)

    state.update({

        "symbol": "MULTI",

        "strategy": "Automatic BUY / SHORT Switching",

        "interval": INTERVAL,

        "usdt_inr": USDT_INR,

        "fee_rate": FEE_RATE,

        "current_price_inr": None,
        "current_price_usdt": None,

        "signal": state["market_mode"],

        "indicators": {}

    })

    state["trades"] = state["trades"][:5000]

    save_state(state)

    print(

        f"Mode={state['market_mode']} "

        f"Scanned={len(analyzed)} "

        f"BUY={len(state['positions'])} "

        f"SHORT={len(state['short_positions'])} "

        f"Cash=₹{state['cash_inr']:.2f} "

        f"Equity=₹{state['equity_inr']:.2f} "

        f"PNL=₹{state['total_pnl_inr']:.2f}",

        flush=True

    )


# =========================================
# SESSION END SQUARE OFF
# =========================================

def finalize_session():

    state = load_state()

    state["trading_halted"] = True

    state["session_status"] = "SESSION_END_SQUARE_OFF"

    state["square_off_reason"] = "Session End - Automatic Square Off"

    print(
        "SESSION COMPLETED: Closing all positions...",
        flush=True
    )

    for attempt in range(1, 6):

        if not state["positions"] and not state["short_positions"]:
            break

        try:
            live_prices = get_live_prices()

        except Exception as error:

            print(
                f"Square-off request failed: {error}",
                flush=True
            )

            live_prices = {}

        for symbol in list(state["positions"].keys()):

            live = live_prices.get(symbol)

            if live and live > 0:

                close_position(
                    state,
                    symbol,
                    live * USDT_INR,
                    "Session End - Automatic Square Off"
                )

        for symbol in list(state["short_positions"].keys()):

            live = live_prices.get(symbol)

            if live and live > 0:

                close_short_position(
                    state,
                    symbol,
                    live * USDT_INR,
                    "Session End - Automatic Square Off"
                )

        update_portfolio_metrics(state)
        save_state(state)

        if state["positions"] or state["short_positions"]:
            time.sleep(2)

    all_closed = (
        not state["positions"]
        and not state["short_positions"]
    )

    state["square_off_completed"] = all_closed

    if all_closed:

        state["emergency_square_off"] = True

        state["session_status"] = "COMPLETED - ALL POSITIONS CLOSED"

        state["status"] = "Session Completed - All Positions Closed"

    else:

        state["session_status"] = "SQUARE_OFF_PENDING_PRICE_ERROR"

        state["status"] = "Session End - Square-off Pending"

    update_portfolio_metrics(state)
    save_state(state)

    print(
        f"FINAL CASH: ₹{state['cash_inr']:.2f}",
        flush=True
    )

    print(
        f"FINAL PNL: ₹{state['total_pnl_inr']:.2f}",
        flush=True
    )


# =========================================
# INITIALIZE SESSION
# =========================================

def initialize_session(state):

    # Do not clear an active protection halt.
    completed = str(
        state.get("session_status", "")
    ).startswith("COMPLETED")

    if completed:

        state["trading_halted"] = False

        state["emergency_square_off"] = False

        state["square_off_completed"] = False

        state["square_off_reason"] = None

        state["btc_guard_trigger_price"] = None

        state["btc_recovery_since"] = None

        state["btc_recovery_seconds"] = 0

        state["btc_price_samples"] = []

        state["market_mode"] = "NEUTRAL"

        state["session_status"] = "RUNNING"

    elif state.get("trading_halted"):

        state["session_status"] = "HALTED - PROTECTION ACTIVE"

    else:

        state["session_status"] = "RUNNING"

    state["equity_high_watermark_inr"] = max(
        float(state.get("equity_high_watermark_inr", INITIAL_BALANCE_INR)),
        portfolio_equity(state)
    )

    state["session_started_at"] = utc_now()

    state["session_end_at"] = (

        datetime.now(timezone.utc)

        + timedelta(seconds=RUN_DURATION_SECONDS)

    ).isoformat()


# =========================================
# MAIN
# =========================================

def main():

    state = load_state()

    initialize_session(state)

    save_state(state)

    print(
        "MULTI-COIN AUTOMATIC BUY / SHORT PAPER BOT STARTED",
        flush=True
    )

    print(
        "Market Direction: Automatic BTC Trend Detection",
        flush=True
    )

    print(
        "Bullish Market: BUY Enabled",
        flush=True
    )

    print(
        "Bearish Market: SHORT Enabled",
        flush=True
    )

    print(
        "Neutral Market: New Entries Disabled",
        flush=True
    )

    print(
        "Live Price Monitoring: 1 Second",
        flush=True
    )

    print(
        "Portfolio Drawdown Protection: 0.8%",
        flush=True
    )

    print(
        "Maximum Combined Positions: 3",
        flush=True
    )

    start_time = time.time()

    next_scan = 0

    while time.time() - start_time < RUN_DURATION_SECONDS:

        try:

            current_state = load_state()

            if (
                time.time() >= next_scan
                and not current_state.get("trading_halted")
            ):

                process_once()

                next_scan = time.time() + CHECK_INTERVAL

            monitor_live_positions()

        except KeyboardInterrupt:

            print("Bot stopped manually.", flush=True)

            break

        except Exception as error:

            print(
                "Bot Error:",
                error,
                flush=True
            )

        time.sleep(LIVE_MONITOR_INTERVAL)

    print(
        "SESSION TIME COMPLETED",
        flush=True
    )

    finalize_session()


if __name__ == "__main__":

    main()