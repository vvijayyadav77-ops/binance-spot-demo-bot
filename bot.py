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
# BTC EMERGENCY PROTECTION
# =========================================

BTC_DROP_PCT = 0.02
BTC_LOOKBACK_SECONDS = 300

BTC_RECOVERY_CHANGE_PCT = -0.005

BTC_RECOVERY_PRICE_TOLERANCE_PCT = 0.005

BTC_RECOVERY_HOLD_SECONDS = 180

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
            "User-Agent": "Momentum-Paper-Bot/5.0"
        }
    )

    with urllib.request.urlopen(
        req,
        timeout=25
    ) as response:

        return json.loads(
            response.read().decode()
        )


# =========================================
# INDICATORS
# =========================================

def ema(values, period):

    alpha = 2 / (period + 1)

    result = [values[0]]

    for value in values[1:]:

        result.append(
            alpha * value +
            (1 - alpha) * result[-1]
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

        rs = (
            avg_gain / avg_loss
            if avg_loss else 999999
        )

        result.append(
            100 - (100 / (1 + rs))
        )

    result.append(result[-1] if result else 50.0)

    return result


def macd(values):

    fast = ema(values, 12)

    slow = ema(values, 26)

    line = [
        a - b
        for a, b in zip(fast, slow)
    ]

    signal = ema(line, 9)

    return line, signal


# =========================================
# LIVE PRICES
# =========================================

def get_live_prices():

    data = api_get(
        "/api/v3/ticker/price"
    )

    prices = {}

    for item in data:

        try:

            prices[item["symbol"]] = float(
                item["price"]
            )

        except (KeyError, ValueError, TypeError):

            continue

    return prices


# =========================================
# TOP 100 COINS
# =========================================

def get_top_coins():

    data = api_get(
        "/api/v3/ticker/24hr"
    )

    exchange = api_get(
        "/api/v3/exchangeInfo"
    )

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
            for x in (
                "UP",
                "DOWN",
                "BULL",
                "BEAR"
            )
        ):
            continue

        try:

            volume = float(
                item["quoteVolume"]
            )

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

    closes = [
        float(x[4])
        for x in closed
    ]

    volumes = [
        float(x[5])
        for x in closed
    ]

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

    volume_avg = (
        sum(volumes[-21:-1]) / 20
    )

    volume_ratio = (

        volumes[-1] / volume_avg

        if volume_avg > 0 else 0

    )

    current_rsi = rsi_values[-1]

    ema_trend_up = (

        fast[-1] > slow[-1]

        and slow[-1] > slow[-4]

    )

    bullish_macd = (
        macd_line[-1] > macd_signal[-1]
    )

    rsi_ok = (
        52 <= current_rsi <= 70
    )

    volume_ok = (
        volume_ratio >= 1.2
    )

    bullish = (

        ema_trend_up

        and bullish_macd

        and rsi_ok

        and volume_ok

        and momentum_3 > 0

        and momentum_6 > 0

    )

    weak_trend = (

        fast[-1] < slow[-1]

        or slow[-1] <= slow[-4]

        or macd_line[-1] < macd_signal[-1]

        or current_rsi < 48

    )

    score = 0

    if fast[-1] > slow[-1]:
        score += 20

    if slow[-1] > slow[-4]:
        score += 15

    if bullish_macd:
        score += 20

    if rsi_ok:
        score += 15

    if momentum_3 > 0:
        score += min(momentum_3 * 5, 10)

    if momentum_6 > 0:
        score += min(momentum_6 * 3, 10)

    if volume_ok:
        score += 10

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

        "macd_bullish": bullish_macd,

        "volume_confirmed": volume_ok,

        "score": round(score, 2),

        "bullish": bullish,

        "weak_trend": weak_trend,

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

        "trades": [],

        "last_processed_candle": None,

        "updated_at": None,

        "status": "Scanning Momentum Coins",

        "strategy": "Momentum + Trend Confirmation",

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

    state = json.loads(
        DATA_FILE.read_text()
    )

    defaults = default_state()

    for key, value in defaults.items():

        state.setdefault(key, value)

    state.setdefault("positions", {})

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
# PORTFOLIO HELPERS
# =========================================

def portfolio_equity(state):

    market_value = sum(

        float(p.get("qty", 0))

        * float(
            p.get(
                "current_price_inr",
                p.get("entry_price_inr", 0)
            )
        )

        for p in state.get("positions", {}).values()

    )

    return (
        float(state.get("cash_inr", 0))
        + market_value
    )


def update_portfolio_metrics(state):

    positions = state["positions"]

    market_value = sum(

        p["qty"] * p["current_price_inr"]

        for p in positions.values()

    )

    unrealized = sum(

        (

            p["current_price_inr"]

            - p["entry_price_inr"]

        ) * p["qty"]

        - p.get("entry_fee_inr", 0)

        for p in positions.values()

    )

    equity = (
        float(state["cash_inr"])
        + market_value
    )

    closed_trades = [

        t for t in state["trades"]

        if t.get("side") == "SELL"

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

    btc_position = positions.get(
        "BTCUSDT", {}
    )

    state.update({

        "cash_inr": round(
            float(state["cash_inr"]), 4
        ),

        "market_value_inr": round(
            market_value, 4
        ),

        "equity_inr": round(
            equity, 4
        ),

        "available_balance_inr": round(
            float(state["cash_inr"]), 4
        ),

        "unrealized_pnl_inr": round(
            unrealized, 4
        ),

        "realized_pnl_inr": round(
            realized, 4
        ),

        "total_pnl_inr": round(
            equity - float(state["initial_balance_inr"]),
            4
        ),

        "total_fees_inr": round(
            fees, 4
        ),

        "total_trades": len(state["trades"]),

        "completed_trades": len(closed_trades),

        "winning_trades": wins,

        "losing_trades": losses,

        "win_rate": round(
            wins / len(closed_trades) * 100, 2
        ) if closed_trades else 0,

        "open_positions": len(positions),

        "btc_qty": btc_position.get("qty", 0),

        "entry_price_inr": btc_position.get(
            "entry_price_inr"
        ),

        "open_position": {

            "side": "BUY" if positions else "NONE",

            "qty_btc": btc_position.get("qty", 0),

            "entry_price_inr": btc_position.get(
                "entry_price_inr"
            ),

            "market_value_inr": round(
                market_value, 4
            )

        },

        "positions": positions,

        "updated_at": utc_now()

    })

    return equity


# =========================================
# BUY
# =========================================

def open_position(state, coin):

    positions = state["positions"]

    symbol = coin["symbol"]

    if state.get("trading_halted"):
        return

    if len(positions) >= MAX_OPEN_POSITIONS:
        return

    if symbol in positions:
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

        "qty": qty,

        "entry_price_inr": price,

        "current_price_inr": price,

        "entry_fee_inr": fee,

        "score": coin["score"],

        "entry_time": utc_now(),

        "highest_price_inr": price,

        "trailing_active": False,

        "trailing_stop_price_inr": None,

        "active_stop_loss_price_inr": (
            price * (1 - STOP_LOSS_PCT)
        ),

        "partial_profit_booked": False,

        "partial_target_price_inr": (
            price * (1 + PARTIAL_PROFIT_PCT)
        ),

        "initial_stop_loss_price_inr": (
            price * (1 - STOP_LOSS_PCT)
        )

    }

    state["trades"].insert(0, {

        "time": utc_now(),

        "symbol": symbol,

        "side": "BUY",

        "price_inr": price,

        "qty": qty,

        "fee_inr": fee,

        "pnl_inr": 0,

        "reason": "Momentum + Trend Confirmation"

    })

    state["status"] = f"BUY: {symbol}"

    print(
        f"BUY {symbol} @ ₹{price:.6f}",
        flush=True
    )


# =========================================
# SELL
# =========================================

def sell_position_fraction(
    state,
    symbol,
    price,
    fraction,
    reason
):

    position = state["positions"].get(symbol)

    if not position:
        return False

    fraction = min(
        max(float(fraction), 0),
        1
    )

    if fraction <= 0:
        return False

    old_qty = float(position["qty"])

    sell_qty = old_qty * fraction

    allocated_entry_fee = (

        float(position.get("entry_fee_inr", 0))

        * fraction

    )

    gross = sell_qty * price

    exit_fee = gross * FEE_RATE

    proceeds = gross - exit_fee

    entry_value = (
        sell_qty * float(position["entry_price_inr"])
    )

    pnl = (

        proceeds

        - entry_value

        - allocated_entry_fee

    )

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

    remaining_entry_fee = (

        float(position.get("entry_fee_inr", 0))

        - allocated_entry_fee

    )

    if remaining_qty <= 1e-12:

        del state["positions"][symbol]

    else:

        position["qty"] = remaining_qty

        position["entry_fee_inr"] = max(
            0.0,
            remaining_entry_fee
        )

    state["status"] = (
        f"SELL: {symbol} - {reason}"
    )

    print(

        f"SELL {symbol} @ ₹{price:.6f} "

        f"QTY={sell_qty:.8f} "

        f"PNL=₹{pnl:.2f} "

        f"Reason={reason}",

        flush=True

    )

    return True


def close_position(state, symbol, price, reason):

    return sell_position_fraction(
        state,
        symbol,
        price,
        1.0,
        reason
    )


# =========================================
# EMERGENCY SQUARE OFF
# =========================================

def square_off_all(state, live_prices, reason):

    state["emergency_square_off"] = True

    state["trading_halted"] = True

    state["square_off_reason"] = reason

    state["status"] = (
        f"EMERGENCY SQUARE-OFF: {reason}"
    )

    for symbol in list(state["positions"].keys()):

        live_usdt = live_prices.get(symbol)

        if live_usdt is None or live_usdt <= 0:

            state["square_off_completed"] = False

            state["session_status"] = (
                "SQUARE_OFF_PENDING_PRICE_ERROR"
            )

            print(
                f"Square-off pending: no fresh price for {symbol}",
                flush=True
            )

            continue

        close_position(

            state,

            symbol,

            live_usdt * USDT_INR,

            reason

        )

    state["square_off_completed"] = (
        len(state["positions"]) == 0
    )

    if state["square_off_completed"]:

        state["session_status"] = (
            "HALTED - ALL POSITIONS CLOSED"
        )

    else:

        state["session_status"] = (
            "SQUARE_OFF_PENDING"
        )

    update_portfolio_metrics(state)

    save_state(state)


# =========================================
# BTC + PORTFOLIO AUTO RECOVERY
# =========================================

def update_btc_guard(state, live_prices):

    btc_usdt = live_prices.get("BTCUSDT")

    if btc_usdt is None or btc_usdt <= 0:
        return False

    now = time.time()

    samples = state.setdefault(
        "btc_price_samples", []
    )

    samples.append({

        "time": now,

        "price": btc_usdt

    })

    cutoff = (
        now - BTC_LOOKBACK_SECONDS - 30
    )

    samples[:] = [

        x for x in samples

        if x["time"] >= cutoff

    ]

    eligible = [

        x for x in samples

        if x["time"] <= now - BTC_LOOKBACK_SECONDS

    ]

    if not eligible:

        state["btc_protection"] = (
            "Collecting 5-minute baseline"
        )

        state["btc_protection_reason"] = (
            "Waiting for full BTC price sample window"
        )

        return False

    baseline = min(

        eligible,

        key=lambda x: abs(

            (now - x["time"])
            - BTC_LOOKBACK_SECONDS

        )

    )

    drop = (
        btc_usdt / baseline["price"]
    ) - 1

    state["btc_5m_change_pct"] = round(
        drop * 100,
        4
    )

    # =====================================
    # AUTO RECOVERY
    # =====================================

    reason = state.get(
        "square_off_reason"
    )

    recovery_reasons = (

        "BTC 5-Minute Drop >= 2%",

        "Portfolio Drawdown >= 0.8% From Peak"

    )

    if (

        state.get("trading_halted")

        and reason in recovery_reasons

    ):

        state["btc_protection"] = (
            "RECOVERY CHECK"
        )

        trigger_price = state.get(
            "btc_guard_trigger_price"
        )

        if not trigger_price or trigger_price <= 0:

            state["btc_protection_reason"] = (
                "Waiting for valid recovery reference price"
            )

            return False

        recovery_price_ok = (

            btc_usdt >= trigger_price *

            (1 - BTC_RECOVERY_PRICE_TOLERANCE_PCT)

        )

        recovery_trend_ok = (

            drop >= PORTFOLIO_RECOVERY_BTC_CHANGE_PCT

        )

        positions_closed = (

            len(state.get("positions", {})) == 0

        )

        if (

            recovery_price_ok

            and recovery_trend_ok

            and positions_closed

        ):

            if not state.get("btc_recovery_since"):

                state["btc_recovery_since"] = now

            duration = (

                now - state["btc_recovery_since"]

            )

            state["btc_recovery_seconds"] = round(
                duration,
                1
            )

            state["btc_protection_reason"] = (

                f"Recovery confirmed: "

                f"{duration:.0f}/"

                f"{BTC_RECOVERY_HOLD_SECONDS} seconds"

            )

            required_hold = (

                PORTFOLIO_RECOVERY_HOLD_SECONDS

                if reason.startswith("Portfolio")

                else BTC_RECOVERY_HOLD_SECONDS

            )

            if duration >= required_hold:

                current_equity = portfolio_equity(
                    state
                )

                state["trading_halted"] = False

                state["emergency_square_off"] = False

                state["square_off_completed"] = True

                state["square_off_reason"] = None

                state["btc_guard_trigger_price"] = None

                state["btc_recovery_since"] = None

                state["btc_recovery_seconds"] = 0

                # Reset portfolio watermark.
                state["equity_high_watermark_inr"] = (
                    current_equity
                )

                state["btc_protection"] = (
                    "RECOVERED - MONITORING"
                )

                state["btc_protection_reason"] = (
                    "Market recovered. Trading resumed."
                )

                state["session_status"] = "RUNNING"

                state["status"] = (
                    "AUTO RECOVERY - TRADING RESUMED"
                )

                print(

                    "AUTO RECOVERY SUCCESSFUL - "
                    "TRADING RESUMED",

                    flush=True

                )

        else:

            state["btc_recovery_since"] = None

            state["btc_recovery_seconds"] = 0

            state["btc_protection_reason"] = (
                "Waiting for BTC price and trend recovery"
            )

        return False

    # =====================================
    # NEW BTC DROP DETECTION
    # =====================================

    if drop <= -BTC_DROP_PCT:

        state["btc_protection"] = "TRIGGERED"

        state["btc_guard_trigger_price"] = btc_usdt

        state["btc_recovery_since"] = None

        state["btc_recovery_seconds"] = 0

        state["btc_protection_reason"] = (

            f"BTC fell {abs(drop) * 100:.2f}% "

            "over rolling 5 minutes"

        )

        print(
            "BTC EMERGENCY PROTECTION TRIGGERED",
            flush=True
        )

        return True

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

        float(

            state.get(

                "equity_high_watermark_inr",

                equity

            )

        ),

        equity

    )

    state["equity_high_watermark_inr"] = high

    drawdown = (

        equity / high - 1

        if high > 0 else 0

    )

    state["portfolio_drawdown_pct"] = round(
        drawdown * 100,
        4
    )

    state["portfolio_high_watermark_inr"] = round(
        high,
        4
    )

    return (
        drawdown <= -PORTFOLIO_DRAWDOWN_PCT
    )


# =========================================
# LIVE PRICE + PROTECTION MONITOR
# =========================================

def refresh_live_prices_and_protect(
    state,
    live_prices
):

    for symbol, position in list(
        state["positions"].items()
    ):

        live_usdt = live_prices.get(symbol)

        if live_usdt is None or live_usdt <= 0:
            continue

        price = live_usdt * USDT_INR

        position["current_price_inr"] = price

        position["highest_price_inr"] = max(

            float(

                position.get(

                    "highest_price_inr",

                    position["entry_price_inr"]

                )

            ),

            price

        )

    # BTC monitoring always active.
    btc_triggered = update_btc_guard(
        state,
        live_prices
    )

    # Portfolio drawdown monitoring.
    drawdown_triggered = check_portfolio_drawdown(
        state
    )

    # =====================================
    # EMERGENCY PROTECTION
    # =====================================

    if not state.get("trading_halted"):

        if btc_triggered:

            square_off_all(

                state,

                live_prices,

                "BTC 5-Minute Drop >= 2%"

            )

            return

        if drawdown_triggered:

            btc_reference = live_prices.get(
                "BTCUSDT"
            )

            state["btc_guard_trigger_price"] = (
                btc_reference
            )

            state["btc_recovery_since"] = None

            state["btc_recovery_seconds"] = 0

            square_off_all(

                state,

                live_prices,

                "Portfolio Drawdown >= 0.8% From Peak"

            )

            return

    # =====================================
    # RETRY PENDING SQUARE OFF
    # =====================================

    if (

        state.get("emergency_square_off")

        and state["positions"]

    ):

        square_off_all(

            state,

            live_prices,

            state.get("square_off_reason")

            or "Emergency Square-Off Retry"

        )

        return

    # =====================================
    # STOP LOSS / PROFIT BOOKING
    # =====================================

    for symbol in list(state["positions"].keys()):

        position = state["positions"].get(symbol)

        if not position:
            continue

        price = float(
            position["current_price_inr"]
        )

        entry = float(
            position["entry_price_inr"]
        )

        change = price / entry - 1

        # Partial Profit Booking
        if (

            not position.get(
                "partial_profit_booked",
                False
            )

            and change >= PARTIAL_PROFIT_PCT

        ):

            did_sell = sell_position_fraction(

                state,

                symbol,

                price,

                PARTIAL_SELL_FRACTION,

                "Partial Profit Booking +1.5% (50%)"

            )

            if (

                did_sell

                and symbol in state["positions"]

            ):

                state["positions"][symbol][
                    "partial_profit_booked"
                ] = True

                position = state["positions"][symbol]

        if symbol not in state["positions"]:
            continue

        position = state["positions"][symbol]

        highest = float(

            position.get(
                "highest_price_inr",
                price
            )

        )

        # Trailing Stop Loss
        if highest >= entry * (
            1 + TRAILING_ACTIVATION_PCT
        ):

            position["trailing_active"] = True

            trailing_stop = (

                highest * (1 - TRAILING_DISTANCE_PCT)

            )

            position["trailing_stop_price_inr"] = (
                trailing_stop
            )

            position["active_stop_loss_price_inr"] = max(

                float(

                    position.get(

                        "initial_stop_loss_price_inr",

                        entry * (1 - STOP_LOSS_PCT)

                    )

                ),

                trailing_stop

            )

        else:

            position["active_stop_loss_price_inr"] = (
                entry * (1 - STOP_LOSS_PCT)
            )

        active_sl = float(
            position["active_stop_loss_price_inr"]
        )

        if price <= active_sl:

            reason = (

                "Trailing Stop Loss"

                if position.get("trailing_active")

                else "Initial Stop Loss"

            )

            close_position(
                state,
                symbol,
                price,
                reason
            )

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

        print(

            "Live price error:",

            error,

            flush=True

        )

        return

    refresh_live_prices_and_protect(
        state,
        live_prices
    )


# =========================================
# PROCESS MARKET
# =========================================

def process_once():

    state = load_state()

    if state.get("trading_halted"):

        print(

            "Trading HALTED - "
            "Protection and Recovery Monitoring Active",

            flush=True

        )

        return

    print(
        "Scanning top 100 coins...",
        flush=True
    )

    live_prices = get_live_prices()

    coins = get_top_coins()

    analyzed = []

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

        raise ValueError(
            "No coins analyzed successfully"
        )

    analyzed.sort(

        key=lambda x: x["score"],

        reverse=True

    )

    state["scanned_coins"] = len(analyzed)

    state["top_momentum_coins"] = analyzed[:10]

    latest_candle = max(
        x["candle_id"] for x in analyzed
    )

    new_candle = (

        state.get("last_processed_candle")

        != latest_candle

    )

    # =====================================
    # TREND WEAKNESS EXIT
    # =====================================

    for symbol in list(state["positions"].keys()):

        position = state["positions"].get(symbol)

        if not position:
            continue

        coin = next(

            (

                x for x in analyzed

                if x["symbol"] == symbol

            ),

            None

        )

        if coin:

            position["score"] = coin["score"]

            if new_candle and coin["weak_trend"]:

                close_position(

                    state,

                    symbol,

                    float(
                        position["current_price_inr"]
                    ),

                    "Trend/Momentum Weakness"

                )

    # =====================================
    # NEW MOMENTUM ENTRIES
    # =====================================

    if (

        new_candle

        and not state.get("trading_halted")

    ):

        candidates = [

            x for x in analyzed

            if x["bullish"]

            and x["score"] >= 75

        ]

        for coin in candidates:

            if (

                len(state["positions"])

                >= MAX_OPEN_POSITIONS

            ):
                break

            open_position(
                state,
                coin
            )

        state["last_processed_candle"] = (
            latest_candle
        )

    update_portfolio_metrics(state)

    state.update({

        "symbol": "MULTI",

        "strategy": "Momentum + Trend Confirmation",

        "interval": INTERVAL,

        "usdt_inr": USDT_INR,

        "fee_rate": FEE_RATE,

        "current_price_inr": None,

        "current_price_usdt": None,

        "signal": "MULTI",

        "indicators": {}

    })

    state["trades"] = state["trades"][:5000]

    save_state(state)

    print(

        f"Scanned={len(analyzed)} "

        f"Open={len(state['positions'])} "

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

    state["session_status"] = (
        "SESSION_END_SQUARE_OFF"
    )

    state["square_off_reason"] = (
        "Session End - Automatic Square Off"
    )

    print(
        "SESSION COMPLETED: Closing all open positions...",
        flush=True
    )

    for attempt in range(1, 6):

        if not state["positions"]:
            break

        try:

            live_prices = get_live_prices()

        except Exception as error:

            print(

                f"Square-off price request failed "
                f"(attempt {attempt}/5): {error}",

                flush=True

            )

            live_prices = {}

        for symbol in list(state["positions"].keys()):

            live_usdt = live_prices.get(symbol)

            if live_usdt is None or live_usdt <= 0:
                continue

            close_position(

                state,

                symbol,

                live_usdt * USDT_INR,

                "Session End - Automatic Square Off"

            )

        update_portfolio_metrics(state)

        save_state(state)

        if state["positions"]:
            time.sleep(2)

    if state["positions"]:

        state["square_off_completed"] = False

        state["session_status"] = (
            "SQUARE_OFF_PENDING_PRICE_ERROR"
        )

        state["status"] = (
            "Session ended - Square-off pending fresh market prices"
        )

        update_portfolio_metrics(state)

        save_state(state)

        print(

            "WARNING: Some positions remain open "
            "because fresh prices were unavailable.",

            flush=True

        )

        return

    state["square_off_completed"] = True

    state["emergency_square_off"] = True

    state["session_status"] = (
        "COMPLETED - ALL POSITIONS CLOSED"
    )

    state["status"] = (
        "6 Hour Session Completed - All Positions Closed"
    )

    update_portfolio_metrics(state)

    save_state(state)

    print(
        "ALL POSITIONS SUCCESSFULLY SQUARED OFF",
        flush=True
    )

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

    state["trading_halted"] = False

    state["emergency_square_off"] = False

    state["square_off_completed"] = False

    state["square_off_reason"] = None

    state["btc_protection"] = "Monitoring"

    state["btc_protection_reason"] = (
        "Watching rolling 5-minute BTC movement"
    )

    state["btc_guard_trigger_price"] = None

    state["btc_recovery_since"] = None

    state["btc_recovery_seconds"] = 0

    state["session_status"] = "RUNNING"

    state["btc_price_samples"] = []

    state["equity_high_watermark_inr"] = (
        portfolio_equity(state)
    )

    state["session_started_at"] = utc_now()

    state["session_end_at"] = (

        datetime.now(timezone.utc)

        + timedelta(
            seconds=RUN_DURATION_SECONDS
        )

    ).isoformat()


# =========================================
# MAIN
# =========================================

def main():

    state = load_state()

    initialize_session(state)

    save_state(state)

    print(
        "Multi-Coin Live Momentum Paper Trading Bot Started",
        flush=True
    )

    print(
        "Strategy: Momentum + Trend Confirmation (No Reversal)",
        flush=True
    )

    print(
        "Live Price Monitoring: 1 Second",
        flush=True
    )

    print(
        "BTC Emergency Recovery: Enabled",
        flush=True
    )

    print(
        "Portfolio Auto Recovery: Enabled",
        flush=True
    )

    print(
        "Recovery Hold: 180 Seconds",
        flush=True
    )

    print(

        "Risk: SL 1.5% | Trail +1% | "
        "Partial Booking +1.5% | "
        "BTC Drop 2% | Portfolio DD 0.8%",

        flush=True

    )

    start_time = time.time()

    next_scan = 0

    while (

        time.time() - start_time

        < RUN_DURATION_SECONDS

    ):

        try:

            current_state = load_state()

            if (

                time.time() >= next_scan

                and not current_state.get(
                    "trading_halted"
                )

            ):

                process_once()

                next_scan = (
                    time.time() + CHECK_INTERVAL
                )

            # Monitoring continues even during HALT.
            monitor_live_positions()

        except KeyboardInterrupt:

            print(
                "Bot stopped manually.",
                flush=True
            )

            break

        except Exception as error:

            print(
                "Bot Error:",
                error,
                flush=True
            )

        time.sleep(
            LIVE_MONITOR_INTERVAL
        )

    print(
        "6 Hour Session Completed.",
        flush=True
    )

    finalize_session()


if __name__ == "__main__":

    main()