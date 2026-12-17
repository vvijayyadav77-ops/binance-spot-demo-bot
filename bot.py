import json
import os
import time
import urllib.parse
import urllib.request
import statistics

from pathlib import Path
from datetime import datetime, timezone
from zoneinfo import ZoneInfo


# =========================================================
# MOMENTUM-ONLY LONG PAPER BOT
# BINANCE SPOT + BINANCE P2P
# NO COINGECKO
# PAPER TRADING ONLY
# =========================================================


# =========================================================
# CONFIGURATION
# =========================================================

BASE_URL = "https://data-api.binance.vision"
P2P_BASE_URL = "https://www.binance.com"

DATA_FILE = Path("data/trading_data.json")

IST = ZoneInfo("Asia/Kolkata")

INITIAL_BALANCE_INR = float(
    os.getenv("INITIAL_BALANCE_INR", "10000")
)

FEE_RATE = float(
    os.getenv("FEE_RATE", "0.001")
)

POSITION_FRACTION = float(
    os.getenv("POSITION_FRACTION", "0.90")
)

MAX_OPEN_POSITIONS = 1

INTERVAL = "5m"

MAX_COINS = int(
    os.getenv("MAX_COINS", "100")
)

CHECK_INTERVAL = 1

SCAN_INTERVAL = int(
    os.getenv("SCAN_INTERVAL", "60")
)


# =========================================================
# BINANCE P2P INR CONVERSION
# =========================================================

USDT_INR = None

USDT_INR_SOURCE = "BINANCE P2P"

USDT_INR_UPDATED_AT = None

USDT_INR_UPDATED_EPOCH = 0

FX_REFRESH_SECONDS = 60

FX_MAX_AGE_SECONDS = 300

_last_fx_attempt = 0

P2P_FIAT = "INR"

P2P_ASSET = "USDT"

P2P_TRADE_TYPE = "SELL"

P2P_AD_LIMIT = 20


# =========================================================
# PROFIT AND LOSS SETTINGS
# =========================================================

TAKE_PROFIT_PCT = 0.03

STOP_LOSS_1_PCT = 0.005

STOP_LOSS_2_PCT = 0.0075

STOP_LOSS_FINAL_PCT = 0.01


# =========================================================
# TRAILING SETTINGS
# =========================================================

TRAILING_ACTIVATION_PCT = 0.01

TRAILING_DISTANCE_PCT = 0.005


# =========================================================
# TIME EXIT
# =========================================================

HOLD_TIMEOUT_SECONDS = 2 * 60 * 60


# =========================================================
# MARKET FILTER
# =========================================================

BTC_MARKET_FILTER = True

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

    return datetime.now(
        timezone.utc
    ).isoformat()


def ist_details():

    current = datetime.now(IST)

    return {
        "date": current.strftime("%Y-%m-%d"),
        "time": current.strftime("%H:%M:%S"),
        "datetime": current.isoformat()
    }


def api_get(path, params=None, timeout=12):

    query = urllib.parse.urlencode(
        params or {}
    )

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


def p2p_get(path, params=None):

    query = urllib.parse.urlencode(
        params or {}
    )

    url = P2P_BASE_URL + path + (
        ("?" + query) if query else ""
    )

    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0",
            "Accept": "application/json",
            "Origin": "https://www.binance.com",
            "Referer": "https://www.binance.com/en/trade"
        }
    )

    with urllib.request.urlopen(
        req,
        timeout=15
    ) as response:

        return json.loads(
            response.read().decode("utf-8")
        )


def money(value):

    return round(
        float(value or 0),
        8
    )


# =========================================================
# BINANCE P2P PRICE EXTRACTION
# UPDATED FLEXIBLE RESPONSE PARSER
# =========================================================

def extract_p2p_prices(data):

    prices = []

    def add_price(value):

        try:

            if value is None:
                return

            price = float(value)

            if 50 < price < 200:

                prices.append(price)

        except (
            TypeError,
            ValueError,
            OverflowError
        ):

            pass

    def walk(obj):

        if isinstance(obj, dict):

            # FORMAT 1:
            # {"adv": {"price": "..." }}

            adv = obj.get("adv")

            if isinstance(adv, dict):

                add_price(
                    adv.get("price")
                )

                add_price(
                    adv.get("advPrice")
                )

            # FORMAT 2:
            # {"price": "..."}

            # Only accept direct price when this
            # dictionary resembles an advertisement.

            ad_keys = {
                "adNo",
                "advNo",
                "advertiser",
                "merchant",
                "tradeMethods",
                "asset",
                "fiat",
                "tradeType",
                "adv"
            }

            if ad_keys.intersection(obj.keys()):

                add_price(
                    obj.get("price")
                )

                add_price(
                    obj.get("advPrice")
                )

                add_price(
                    obj.get("unitPrice")
                )

            # Search nested response structures.

            for value in obj.values():

                if isinstance(
                    value,
                    (dict, list)
                ):

                    walk(value)

        elif isinstance(obj, list):

            for item in obj:

                walk(item)

    walk(data)

    # Remove duplicate values.

    return sorted(
        set(prices)
    )


# =========================================================
# BINANCE P2P INR RATE
# =========================================================

def get_p2p_prices():

    data = p2p_get(
        "/bapi/c2c/v1/public/c2c/agent/ad-list",
        {
            "fiat": P2P_FIAT,
            "asset": P2P_ASSET,
            "tradeType": P2P_TRADE_TYPE,
            "limit": P2P_AD_LIMIT,
            "order": "price"
        }
    )

    if not isinstance(data, dict):

        raise RuntimeError(
            "Invalid Binance P2P response type: "
            + type(data).__name__
        )

    if data.get("success") is False:

        raise RuntimeError(
            "Binance P2P API unsuccessful: "
            + str(
                data.get(
                    "message",
                    data.get("msg", "Unknown error")
                )
            )
        )

    if data.get("code") not in (
        None,
        "000000",
        0,
        "0"
    ):

        raise RuntimeError(
            "Binance P2P API error code: "
            + str(data.get("code"))
            + " | "
            + str(
                data.get(
                    "message",
                    data.get("msg", "")
                )
            )
        )

    response_data = data.get(
        "data",
        data
    )

    prices = extract_p2p_prices(
        response_data
    )

    if not prices:

        response_keys = list(
            data.keys()
        )

        data_type = type(
            response_data
        ).__name__

        raise RuntimeError(
            "No readable INR advertisements. "
            f"Response keys={response_keys}, "
            f"data type={data_type}"
        )

    prices.sort()

    rate = statistics.median(
        prices
    )

    if not 50 < rate < 200:

        raise RuntimeError(
            "Invalid USDT/INR conversion rate: "
            + str(rate)
        )

    print(
        f"P2P advertisements found: {len(prices)}"
    )

    return rate


# =========================================================
# FRESH INR RATE
# =========================================================

def get_fresh_fx_rate():

    if USDT_INR is None:
        return None

    age = (
        time.time()
        - USDT_INR_UPDATED_EPOCH
    )

    if age > FX_MAX_AGE_SECONDS:

        return None

    return USDT_INR


def refresh_usdt_inr_rate(force=False):

    global USDT_INR
    global USDT_INR_UPDATED_AT
    global USDT_INR_UPDATED_EPOCH
    global _last_fx_attempt

    current_time = time.time()

    if (
        not force
        and current_time - _last_fx_attempt
        < FX_REFRESH_SECONDS
    ):

        return USDT_INR

    _last_fx_attempt = current_time

    try:

        rate = get_p2p_prices()

        USDT_INR = rate

        USDT_INR_UPDATED_AT = now_iso()

        USDT_INR_UPDATED_EPOCH = time.time()

        print(
            f"BINANCE P2P LIVE USDT/INR: ₹{rate:.4f}"
        )

        return rate

    except Exception as exc:

        print(
            "BINANCE P2P INR ERROR:",
            repr(exc)
        )

        if get_fresh_fx_rate() is None:

            print(
                "INR RATE UNAVAILABLE - NEW BUY BLOCKED"
            )

        return USDT_INR


def require_fresh_fx_rate():

    refresh_usdt_inr_rate()

    rate = get_fresh_fx_rate()

    if rate is None:

        raise RuntimeError(
            "Fresh Binance P2P INR rate unavailable. "
            "New BUY blocked."
        )

    return rate


def get_accounting_fx_rate(position=None):

    fresh_rate = get_fresh_fx_rate()

    if fresh_rate is not None:

        return fresh_rate

    if USDT_INR is not None:

        return USDT_INR

    if position:

        saved_rate = float(
            position.get(
                "entry_fx_rate",
                0
            )
        )

        if saved_rate > 0:

            return saved_rate

        entry_usdt = float(
            position.get(
                "entry_price_usdt",
                0
            )
        )

        entry_inr = float(
            position.get(
                "entry_price_inr",
                0
            )
        )

        if entry_usdt > 0 and entry_inr > 0:

            return entry_inr / entry_usdt

    return None


# =========================================================
# LOAD STATE
# =========================================================

def load_state():

    global USDT_INR
    global USDT_INR_UPDATED_AT
    global USDT_INR_UPDATED_EPOCH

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

            state.setdefault("order_history", [])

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

            if len(state["positions"]) > 1:

                raise RuntimeError(
                    "More than one open position found."
                )

            conversion = state.get(
                "conversion",
                {}
            )

            try:

                saved_rate = float(
                    conversion.get(
                        "usdt_inr",
                        0
                    )
                )

                saved_epoch = float(
                    conversion.get(
                        "updated_at_epoch",
                        0
                    )
                )

                if (
                    saved_rate > 0
                    and saved_epoch > 0
                    and time.time() - saved_epoch
                    <= FX_MAX_AGE_SECONDS
                ):

                    USDT_INR = saved_rate

                    USDT_INR_UPDATED_AT = conversion.get(
                        "updated_at"
                    )

                    USDT_INR_UPDATED_EPOCH = saved_epoch

            except Exception:

                pass

            for p in state["positions"]:

                p.setdefault(
                    "original_quantity",
                    p["quantity"]
                )

                p.setdefault(
                    "original_invested_inr",
                    p.get("invested_inr", 0)
                )

                p.setdefault(
                    "partial_exit_05_done",
                    False
                )

                p.setdefault(
                    "partial_exit_075_done",
                    False
                )

                p.setdefault(
                    "final_stop_done",
                    False
                )

                p.setdefault(
                    "best_price_usdt",
                    p["entry_price_usdt"]
                )

                p.setdefault(
                    "trailing_stop_usdt",
                    0
                )

                p.setdefault(
                    "profit_shield_active",
                    False
                )

                if not p.get("entry_fx_rate"):

                    entry_usdt = float(
                        p.get("entry_price_usdt", 0)
                    )

                    entry_inr = float(
                        p.get("entry_price_inr", 0)
                    )

                    if entry_usdt > 0 and entry_inr > 0:

                        p["entry_fx_rate"] = (
                            entry_inr / entry_usdt
                        )

                p.setdefault(
                    "entry_time_ist",
                    p.get("entry_time", now_iso())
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

        "order_history": [],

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

        float(
            p.get("unrealised_pnl_inr", 0)
        )

        for p in positions
    )

    fx_rate = get_accounting_fx_rate(
        positions[0] if positions else None
    )

    position_value = 0

    for p in positions:

        price = float(
            p.get(
                "current_price_usdt",
                p["entry_price_usdt"]
            )
        )

        quantity = float(
            p.get("quantity", 0)
        )

        if fx_rate is not None:

            position_value += (
                quantity * price * fx_rate
            )

        else:

            position_value += float(
                p.get(
                    "current_value_inr",
                    p.get("invested_inr", 0)
                )
            )

    equity = (
        float(state["cash_inr"])
        + position_value
    )

    state["updated_at"] = now_iso()

    state["bot_status"] = bot_status

    state["error"] = error

    fresh_rate = get_fresh_fx_rate()

    state["conversion"] = {

        "usdt_inr": (
            money(USDT_INR)
            if USDT_INR is not None
            else None
        ),

        "source": "BINANCE P2P",

        "updated_at": USDT_INR_UPDATED_AT,

        "updated_at_epoch": USDT_INR_UPDATED_EPOCH,

        "refresh_seconds": FX_REFRESH_SECONDS,

        "max_age_seconds": FX_MAX_AGE_SECONDS,

        "status": (
            "LIVE"
            if fresh_rate is not None
            else (
                "CACHED"
                if USDT_INR is not None
                else "UNAVAILABLE"
            )
        )
    }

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

        "stop_loss_pct": 1.0,

        "stop_loss_1_pct": 0.50,

        "stop_loss_2_pct": 0.75,

        "take_profit_pct": 3.0,

        "trailing_activation_pct": 1.0,

        "trailing_distance_pct": 0.50,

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

    result = sum(
        values[:period]
    ) / period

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

        change = (
            values[i] - values[i - 1]
        )

        gains.append(
            max(change, 0)
        )

        losses.append(
            max(-change, 0)
        )

    avg_gain = sum(gains) / period

    avg_loss = sum(losses) / period

    for i in range(period + 1, len(values)):

        change = (
            values[i] - values[i - 1]
        )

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

    return 100 - (
        100 / (1 + rs)
    )


def macd_histogram(values):

    if len(values) < 35:
        return None

    fast = []

    slow = []

    for end in range(
        1,
        len(values) + 1
    ):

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

    signal = ema(
        macd_line,
        9
    )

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

    rows, closes, volumes = (
        get_closed_candles(symbol)
    )

    if len(closes) < 35:
        return None

    e9 = ema(closes, 9)

    e21 = ema(closes, 21)

    previous_e21 = ema(
        closes[:-1],
        21
    )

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

        except (
            TypeError,
            ValueError
        ):

            continue

        if (
            quote_volume >= 1_000_000
            and price > 0
        ):

            eligible.append(
                (
                    quote_volume,
                    symbol,
                    price
                )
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

    except Exception as exc:

        print(
            "BTC filter error:",
            repr(exc)
        )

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

    try:

        fx_rate = require_fresh_fx_rate()

    except Exception as exc:

        print(
            "BUY BLOCKED:",
            str(exc)
        )

        return

    entry = float(
        metrics["price"]
    )

    budget = (
        float(state["cash_inr"])
        * POSITION_FRACTION
    )

    if budget < 100:
        return

    fee = budget * FEE_RATE

    principal = budget - fee

    quantity = principal / (
        entry * fx_rate
    )

    if quantity <= 0:
        return

    state["cash_inr"] -= budget

    state["total_fees_inr"] += fee

    entry_ist = ist_details()

    position = {

        "symbol": symbol,

        "strategy": "MOMENTUM",

        "side": "LONG",

        "entry_time": now_iso(),

        "entry_time_ist": entry_ist["datetime"],

        "entry_date_ist": entry_ist["date"],

        "entry_clock_ist": entry_ist["time"],

        "entry_timestamp": time.time(),

        "entry_price_usdt": entry,

        "entry_fx_rate": fx_rate,

        "entry_price_inr": money(
            entry * fx_rate
        ),

        "current_price_usdt": entry,

        "current_price_inr": money(
            entry * fx_rate
        ),

        "current_value_inr": money(
            quantity * entry * fx_rate
        ),

        "quantity": quantity,

        "original_quantity": quantity,

        "invested_inr": money(
            principal
        ),

        "original_invested_inr": money(
            principal
        ),

        "entry_fee_inr": money(
            fee
        ),

        "target_price_inr": money(
            entry
            * (1 + TAKE_PROFIT_PCT)
            * fx_rate
        ),

        "stop_loss_price_inr": money(
            entry
            * (1 - STOP_LOSS_FINAL_PCT)
            * fx_rate
        ),

        "trailing_stop_inr": 0,

        "trailing_stop_usdt": 0,

        "best_price_usdt": entry,

        "profit_shield_active": False,

        "locked_profit_pct": 0,

        "partial_exit_05_done": False,

        "partial_exit_075_done": False,

        "final_stop_done": False,

        "unrealised_pnl_inr": 0,

        "holding_duration_seconds": 0,

    }

    state["positions"] = [position]

    state.setdefault(
        "order_history",
        []
    ).append({

        "event": "BUY",

        "symbol": symbol,

        "side": "LONG",

        "strategy": "MOMENTUM",

        "time": now_iso(),

        "date_ist": entry_ist["date"],

        "time_ist": entry_ist["time"],

        "datetime_ist": entry_ist["datetime"],

        "price_usdt": money(entry),

        "price_inr": money(
            entry * fx_rate
        ),

        "usdt_inr": money(fx_rate),

        "quantity": money(quantity),

        "amount_inr": money(budget),

        "fee_inr": money(fee),

        "reason": "Momentum Entry"

    })

    state["order_history"] = (
        state["order_history"][-500:]
    )

    print(
        f"OPEN LONG: {symbol} | "
        f"Budget ₹{budget:.2f} | "
        f"USDT/INR ₹{fx_rate:.4f} | "
        f"Quantity {quantity:.8f}"
    )


# =========================================================
# SELL QUANTITY / PARTIAL EXIT
# =========================================================

def sell_quantity(
    state,
    position,
    sell_qty,
    price,
    reason
):

    current_qty = float(
        position["quantity"]
    )

    sell_qty = min(
        float(sell_qty),
        current_qty
    )

    if sell_qty <= 0:
        return

    entry = float(
        position["entry_price_usdt"]
    )

    total_entry_fee = float(
        position.get("entry_fee_inr", 0)
    )

    entry_fx_rate = float(
        position.get(
            "entry_fx_rate",
            0
        )
    )

    if entry_fx_rate <= 0:

        entry_inr = float(
            position.get("entry_price_inr", 0)
        )

        if entry > 0 and entry_inr > 0:

            entry_fx_rate = (
                entry_inr / entry
            )

    exit_fx_rate = get_accounting_fx_rate(
        position
    )

    if not exit_fx_rate:

        if entry_fx_rate > 0:

            exit_fx_rate = entry_fx_rate

        else:

            raise RuntimeError(
                "No INR rate or saved entry rate for SELL."
            )

    if entry_fx_rate <= 0:

        entry_fx_rate = exit_fx_rate

    entry_fee = (
        total_entry_fee
        * sell_qty
        / current_qty
    )

    entry_value = (
        sell_qty
        * entry
        * entry_fx_rate
    )

    exit_value = (
        sell_qty
        * price
        * exit_fx_rate
    )

    exit_fee = (
        exit_value * FEE_RATE
    )

    gross_pnl = (
        exit_value - entry_value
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

    stats["realised_pnl_inr"] += net_pnl

    remaining_qty = (
        current_qty - sell_qty
    )

    position["quantity"] = max(
        0,
        remaining_qty
    )

    position["entry_fee_inr"] = money(
        max(
            0,
            total_entry_fee - entry_fee
        )
    )

    position["remaining_invested_inr"] = money(
        position["original_invested_inr"]
        * (
            position["quantity"]
            / position["original_quantity"]
        )
    )

    sell_ist = ist_details()

    trade_record = {

        "time": now_iso(),

        "date_ist": sell_ist["date"],

        "time_ist": sell_ist["time"],

        "datetime_ist": sell_ist["datetime"],

        "symbol": position["symbol"],

        "strategy": "MOMENTUM",

        "side": "LONG",

        "entry_price_inr": money(
            entry * entry_fx_rate
        ),

        "exit_price_inr": money(
            price * exit_fx_rate
        ),

        "entry_fx_rate": money(
            entry_fx_rate
        ),

        "exit_fx_rate": money(
            exit_fx_rate
        ),

        "quantity_sold": money(
            sell_qty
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

        "remaining_quantity": money(
            position["quantity"]
        ),

    }

    state.setdefault(
        "trades",
        []
    ).append(trade_record)

    state["trades"] = (
        state["trades"][-500:]
    )

    state.setdefault(
        "order_history",
        []
    ).append({

        "event": "SELL",

        "symbol": position["symbol"],

        "side": "LONG",

        "strategy": "MOMENTUM",

        "time": now_iso(),

        "date_ist": sell_ist["date"],

        "time_ist": sell_ist["time"],

        "datetime_ist": sell_ist["datetime"],

        "price_usdt": money(price),

        "price_inr": money(
            price * exit_fx_rate
        ),

        "usdt_inr": money(exit_fx_rate),

        "quantity": money(sell_qty),

        "amount_inr": money(exit_value),

        "fee_inr": money(exit_fee),

        "net_pnl_inr": money(net_pnl),

        "reason": reason,

        "remaining_quantity": money(
            position["quantity"]
        )

    })

    state["order_history"] = (
        state["order_history"][-500:]
    )

    print(
        f"SELL: {position['symbol']} | "
        f"Reason: {reason} | "
        f"Sold: {sell_qty:.8f} | "
        f"Remaining: {position['quantity']:.8f} | "
        f"Net PNL: ₹{net_pnl:.2f}"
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

    remaining = float(
        position["quantity"]
    )

    if remaining > 0:

        sell_quantity(
            state,
            position,
            remaining,
            price,
            reason
        )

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

    print(
        f"SQUARE OFF: {position['symbol']} | "
        f"Reason: {reason}"
    )

    state["positions"] = []


# =========================================================
# UPDATE OPEN POSITION
# =========================================================

def update_open_position(state):

    if not state["positions"]:
        return

    position = state["positions"][0]

    refresh_usdt_inr_rate()

    price = get_price(
        position["symbol"]
    )

    entry = float(
        position["entry_price_usdt"]
    )

    quantity = float(
        position["quantity"]
    )

    if quantity <= 0:

        state["positions"] = []

        return

    fx_rate = get_accounting_fx_rate(
        position
    )

    entry_fx_rate = float(
        position.get(
            "entry_fx_rate",
            fx_rate or 0
        )
    )

    if entry_fx_rate <= 0:
        entry_fx_rate = fx_rate or 0

    if fx_rate is not None:

        current_value = (
            quantity * price * fx_rate
        )

        entry_value = (
            quantity * entry * entry_fx_rate
        )

        entry_fee = float(
            position.get(
                "entry_fee_inr",
                0
            )
        )

        estimated_exit_fee = (
            current_value * FEE_RATE
        )

        net_unrealised = (

            current_value

            - entry_value

            - entry_fee

            - estimated_exit_fee
        )

        position["current_price_inr"] = money(
            price * fx_rate
        )

        position["current_value_inr"] = money(
            current_value
        )

        position["unrealised_pnl_inr"] = money(
            net_unrealised
        )

    position["current_price_usdt"] = price

    # BEST PRICE

    best_price = max(

        float(
            position.get(
                "best_price_usdt",
                entry
            )
        ),

        price
    )

    position["best_price_usdt"] = best_price

    # TRAILING ACTIVATION

    position["profit_shield_active"] = (

        best_price >= (
            entry
            * (1 + TRAILING_ACTIVATION_PCT)
        )
    )

    if position["profit_shield_active"]:

        trailing_price = (

            best_price
            * (1 - TRAILING_DISTANCE_PCT)
        )

        old_trailing = float(
            position.get(
                "trailing_stop_usdt",
                0
            )
        )

        trailing_price = max(
            trailing_price,
            old_trailing
        )

        position["trailing_stop_usdt"] = (
            trailing_price
        )

        if fx_rate is not None:

            position["trailing_stop_inr"] = money(
                trailing_price * fx_rate
            )

        position["locked_profit_pct"] = money(
            (
                trailing_price / entry - 1
            ) * 100
        )

    trailing = float(
        position.get(
            "trailing_stop_usdt",
            0
        )
    )

    # PROFIT TARGET +3%

    target_price = (
        entry * (1 + TAKE_PROFIT_PCT)
    )

    if price >= target_price:

        close_position(
            state,
            price,
            "Profit Target +3%"
        )

        return

    # TRAILING STOP

    if (
        trailing > 0
        and price <= trailing
    ):

        close_position(
            state,
            price,
            "Profit Trailing Stop 0.50%"
        )

        return

    # STOP LOSS 1: -0.50%

    if (
        price <= entry * (
            1 - STOP_LOSS_1_PCT
        )

        and not position.get(
            "partial_exit_05_done",
            False
        )
    ):

        sell_qty = (
            float(
                position["original_quantity"]
            ) * 0.50
        )

        position["partial_exit_05_done"] = True

        sell_quantity(
            state,
            position,
            sell_qty,
            price,
            "Step 1 Stop Loss -0.50% SELL 50%"
        )

    # STOP LOSS 2: -0.75%

    if (
        price <= entry * (
            1 - STOP_LOSS_2_PCT
        )

        and not position.get(
            "partial_exit_075_done",
            False
        )
    ):

        sell_qty = (
            float(position["quantity"]) * 0.50
        )

        position["partial_exit_075_done"] = True

        sell_quantity(
            state,
            position,
            sell_qty,
            price,
            "Step 2 Stop Loss -0.75% SELL HALF REMAINING"
        )

    # STOP LOSS 3: -1.00%

    if price <= entry * (
        1 - STOP_LOSS_FINAL_PCT
    ):

        position["final_stop_done"] = True

        close_position(
            state,
            price,
            "Final Stop Loss -1.00%"
        )

        return

    # 2 HOUR TIME EXIT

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
            "2-Hour Time Exit"
        )

        return


# =========================================================
# MARKET SCANNER
# =========================================================

def scan_market(state):

    refresh_usdt_inr_rate()

    fx_rate = get_fresh_fx_rate()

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

            price_inr = (

                money(
                    metrics["price"] * fx_rate
                )

                if fx_rate is not None

                else None
            )

            item = {

                "symbol": symbol,

                "price": price_inr,

                "price_inr": price_inr,

                "price_usdt": money(
                    metrics["price"]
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
        bullish_list[:5]
        + bearish_list[:5]
    )

    state["last_scan"] = now_iso()

    state["last_scan_symbols"] = len(symbols)

    print(
        f"Scan complete | "
        f"BTC={btc_trend} | "
        f"Momentum signals={len(candidates)} | "
        f"Open={len(state['positions'])} | "
        f"INR RATE={fx_rate}"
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
        f"Max Positions {MAX_OPEN_POSITIONS}"
    )

    print(
        "BINANCE SPOT MARKET DATA ENABLED"
    )

    print(
        "BINANCE P2P INR CONVERSION ENABLED"
    )

    print(
        "NO COINGECKO"
    )

    print(
        "PAPER TRADING ONLY - NO REAL ORDERS"
    )

    print(
        "PROFIT TARGET: +3%"
    )

    print(
        "STOP LOSS 1: -0.50% = SELL 50%"
    )

    print(
        "STOP LOSS 2: -0.75% = SELL HALF REMAINING"
    )

    print(
        "STOP LOSS 3: -1.00% = SELL ALL REMAINING"
    )

    print(
        "TRAILING ACTIVATION: +1%"
    )

    print(
        "TRAILING DISTANCE: 0.50%"
    )

    next_scan = 0

    while True:

        try:

            refresh_usdt_inr_rate()

            # MANAGE EXISTING POSITION FIRST

            if state["positions"]:

                update_open_position(state)

            # MARKET SCAN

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

            try:

                save_state(
                    state,
                    "RUNNING",
                    str(exc)
                )

            except Exception as save_exc:

                print(
                    "State save error:",
                    repr(save_exc)
                )

            time.sleep(5)


# =========================================================
# START
# =========================================================

if __name__ == "__main__":

    main()