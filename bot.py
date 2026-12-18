import json
import os
import time
import math
import urllib.request
import urllib.parse
import urllib.error
import traceback

from pathlib import Path
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo


# ============================================================
# BINANCE SPOT LONG-ONLY PAPER BOT
# CONSTITUTION V1.0
# MOMENTUM ONLY
# PAPER TRADING ONLY
#
# COIN DATA: BINANCE SPOT
# INR CONVERSION: CURRENCYFREAKS OPEN RATES
# NO API KEY REQUIRED
# ============================================================


ROOT = Path(__file__).resolve().parent

DATA_FILE = ROOT / "data" / "trading_data.json"

BASE_URL = "https://data-api.binance.vision"

CURRENCYFREAKS_URL = (
    "https://open-rates.currencyfreaks.com/rates"
)

INTERVAL = "5m"

MAX_COINS = int(os.getenv("MAX_COINS", "100"))

MAX_OPEN_POSITIONS = 1

INITIAL_BALANCE_INR = float(
    os.getenv("INITIAL_BALANCE_INR", "10000")
)

POSITION_FRACTION = 0.90

FEE_RATE = 0.001

CHECK_INTERVAL = int(os.getenv("CHECK_INTERVAL", "30"))

SAVE_INTERVAL = int(os.getenv("SAVE_INTERVAL", "30"))

SESSION_HOURS = float(os.getenv("SESSION_HOURS", "5.7"))

MIN_QUOTE_VOLUME_USDT = float(
    os.getenv("MIN_QUOTE_VOLUME_USDT", "1000000")
)

TOP_WATCHLIST = 30

TZ = ZoneInfo("Asia/Kolkata")

# CurrencyFreaks free endpoint publishes daily reference rates.
# Cache locally for 6 hours to avoid unnecessary requests.

CURRENCY_RATE_CACHE_SECONDS = 6 * 60 * 60

_currency_rate_cache = {
    "data": None,
    "fetched_at": 0
}


EXCLUDED_BASES = {
    "USDC", "FDUSD", "TUSD", "USDP",
    "DAI", "EUR", "BUSD", "UST",
    "USDE", "USDS", "USDD",
    "AEUR", "EURI", "USDT"
}

EXCLUDED_WORDS = ("UP", "DOWN", "BULL", "BEAR")


# ============================================================
# TIME
# ============================================================

def now_utc():

    return datetime.now(timezone.utc)


def iso(dt=None):

    return (dt or now_utc()).isoformat()


def timestamp():

    return time.time()


# ============================================================
# SAFE NUMBER
# ============================================================

def safe_float(value, default=0.0):

    try:

        x = float(value)

        if math.isfinite(x):

            return x

    except (TypeError, ValueError, OverflowError):

        pass

    return default


# ============================================================
# HTTP
# ============================================================

def http_json(url, timeout=15):

    req = urllib.request.Request(

        url,

        headers={

            "User-Agent":
                "Mozilla/5.0 ConstitutionPaperBot/1.0",

            "Accept": "application/json"
        }
    )

    with urllib.request.urlopen(

        req,

        timeout=timeout

    ) as response:

        raw = response.read().decode("utf-8")

        return json.loads(raw)


def api(path, params=None):

    query = urllib.parse.urlencode(params or {})

    url = BASE_URL + path

    if query:

        url += "?" + query

    return http_json(url)


# ============================================================
# INR CONVERSION
# CURRENCYFREAKS OPEN RATES
# NO API KEY REQUIRED
# DAILY USD/INR REFERENCE RATE
# ============================================================

def get_fiat_usdt_inr():

    global _currency_rate_cache

    current_time = time.time()

    # --------------------------------------------------------
    # CACHE CHECK
    # --------------------------------------------------------

    cached = _currency_rate_cache.get("data")

    cache_age = (

        current_time
        - _currency_rate_cache.get("fetched_at", 0)

    )

    if (

        cached

        and cache_age < CURRENCY_RATE_CACHE_SECONDS

    ):

        result = dict(cached)

        result["cache_used"] = True

        result["cache_age_seconds"] = int(cache_age)

        return result

    # --------------------------------------------------------
    # FETCH CURRENCYFREAKS
    # --------------------------------------------------------

    try:

        result = http_json(

            CURRENCYFREAKS_URL,

            timeout=20
        )

        if not isinstance(result, dict):

            raise ValueError(
                "INVALID_CURRENCYFREAKS_RESPONSE"
            )

        rates = result.get("rates")

        if not isinstance(rates, dict):

            raise ValueError(
                "CURRENCYFREAKS_RATES_MISSING"
            )

        base_currency = str(
            result.get("base", "")
        ).upper()

        if base_currency != "USD":

            raise ValueError(
                "UNEXPECTED_BASE_CURRENCY: "
                + base_currency
            )

        usd_inr = safe_float(

            rates.get("INR"),

            None
        )

        if usd_inr is None or usd_inr <= 0:

            raise ValueError(
                "INVALID_USD_INR_RATE"
            )

        rate_date = result.get("date")

        if not rate_date:

            raise ValueError(
                "RATE_DATE_MISSING"
            )

        # USDT is treated as approximately equal to USD.
        # This is a reference conversion, not an actual
        # USDT/INR exchange execution price.

        usdt_inr = usd_inr

        fetched_at = iso()

        fetched_at_ist = (

            now_utc()
            .astimezone(TZ)
            .isoformat()

        )

        conversion = {

            "buy": usdt_inr,

            "sell": usdt_inr,

            "mid": usdt_inr,

            "usd_inr": usd_inr,

            "usdt_inr": usdt_inr,

            "source":
                "CURRENCYFREAKS OPEN RATES",

            "source_url":
                CURRENCYFREAKS_URL,

            "base_currency": "USD",

            "target_currency": "INR",

            "usdt_usd_assumption": 1.0,

            "rate_date": rate_date,

            "fetched_at": fetched_at,

            "fetched_at_ist": fetched_at_ist,

            "available": True,

            "status":
                "AVAILABLE_DAILY_REFERENCE",

            "rate_type":
                "DAILY_REFERENCE_NOT_LIVE_MARKET",

            "cache_used": False,

            "cache_age_seconds": 0,

            "error": None
        }

        _currency_rate_cache = {

            "data": conversion,

            "fetched_at": current_time
        }

        return dict(conversion)

    except Exception as exc:

        error = (

            type(exc).__name__
            + ": "
            + str(exc)[:200]

        )

        print(

            "CURRENCYFREAKS ERROR:",

            error
        )

        return {

            "buy": None,

            "sell": None,

            "mid": None,

            "usd_inr": None,

            "usdt_inr": None,

            "source":
                "CURRENCYFREAKS OPEN RATES",

            "source_url":
                CURRENCYFREAKS_URL,

            "available": False,

            "status": "UNAVAILABLE",

            "rate_type":
                "DAILY_REFERENCE",

            "cache_used": False,

            "error": error,

            "updated_at": iso()
        }


# ============================================================
# STATE
# ============================================================

def default_state():

    return {

        "schema_version": 2,

        "constitution_version": "1.0",

        "initial_balance_inr": INITIAL_BALANCE_INR,

        "cash_inr": INITIAL_BALANCE_INR,

        "realised_pnl_inr": 0.0,

        "total_fees_inr": 0.0,

        "positions": [],

        "trades": [],

        "watchlist": [],

        "market": {},

        "session": {},

        "last_update": None,

        "bot_status": "STARTING",

        "errors": []
    }


def load_state():

    defaults = default_state()

    if not DATA_FILE.exists():

        return defaults

    try:

        loaded = json.loads(

            DATA_FILE.read_text(
                encoding="utf-8"
            )
        )

        if not isinstance(loaded, dict):

            raise ValueError(
                "STATE IS NOT A JSON OBJECT"
            )

        # Preserve existing data.

        for key, value in defaults.items():

            loaded.setdefault(key, value)

        if not isinstance(loaded["positions"], list):

            loaded["positions"] = []

        if not isinstance(loaded["trades"], list):

            loaded["trades"] = []

        if not isinstance(loaded["watchlist"], list):

            loaded["watchlist"] = []

        if not isinstance(loaded["market"], dict):

            loaded["market"] = {}

        if not isinstance(loaded["session"], dict):

            loaded["session"] = {}

        if not isinstance(loaded["errors"], list):

            loaded["errors"] = []

        # Normalize old positions.

        for pos in loaded["positions"]:

            if not isinstance(pos, dict):

                continue

            pos.setdefault(

                "original_quantity",

                safe_float(pos.get("quantity"))
            )

            pos.setdefault(

                "trailing_active",

                False
            )

            pos.setdefault(

                "trailing_stop_usdt",

                None
            )

            pos.setdefault(

                "trailing_stop_inr",

                None
            )

            pos.setdefault(

                "stop_50_done",

                False
            )

            pos.setdefault(

                "stop_75_done",

                False
            )

            pos.setdefault(

                "highest_price_usdt",

                safe_float(
                    pos.get("entry_price_usdt")
                )
            )

        return loaded

    except Exception as exc:

        print(
            "STATE LOAD ERROR:",
            repr(exc)
        )

        raise RuntimeError(

            "Existing trading_data.json could not be loaded. "
            "Fix the JSON before starting a new session."

        ) from exc


def save_state(state):

    DATA_FILE.parent.mkdir(

        parents=True,

        exist_ok=True
    )

    tmp = DATA_FILE.with_suffix(".tmp")

    tmp.write_text(

        json.dumps(

            state,

            indent=2,

            ensure_ascii=False,

            allow_nan=False
        ),

        encoding="utf-8"
    )

    tmp.replace(DATA_FILE)


# ============================================================
# INDICATORS
# ============================================================

def ema(values, period):

    if len(values) < period:

        return []

    k = 2.0 / (period + 1.0)

    out = [

        sum(values[:period]) / period

    ]

    for value in values[period:]:

        out.append(

            value * k
            + out[-1] * (1.0 - k)

        )

    return out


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

    e12 = ema(values, 12)

    e26 = ema(values, 26)

    if not e12 or not e26:

        return None

    aligned12 = e12[14:]

    if len(aligned12) < 9:

        return None

    macd_line = [

        a - b

        for a, b in zip(aligned12, e26)

    ]

    signal = ema(macd_line, 9)

    if not signal:

        return None

    return macd_line[-1] - signal[-1]


# ============================================================
# KLINES
# ============================================================

def get_klines(symbol, limit=100):

    rows = api(

        "/api/v3/klines",

        {

            "symbol": symbol,

            "interval": INTERVAL,

            "limit": limit
        }
    )

    now_ms = int(time.time() * 1000)

    return [

        row for row in rows

        if int(row[6]) < now_ms

    ]


# ============================================================
# STRATEGY ANALYSIS
# ============================================================

def analyze_symbol(symbol, current_price):

    rows = get_klines(symbol, 100)

    if len(rows) < 35:

        return {

            "symbol": symbol,

            "eligible": False,

            "reason": "INSUFFICIENT_CANDLES"
        }

    closes = [

        float(row[4])

        for row in rows

    ]

    volumes = [

        float(row[5])

        for row in rows

    ]

    e9 = ema(closes, 9)

    e21 = ema(closes, 21)

    if len(e9) < 2 or len(e21) < 2:

        return {

            "symbol": symbol,

            "eligible": False,

            "reason": "INDICATOR_DATA_MISSING"
        }

    current_rsi = rsi(closes, 14)

    hist = macd_histogram(closes)

    avg_vol = sum(volumes[-21:-1]) / 20

    checks = {

        "ema9_above_ema21":
            e9[-1] > e21[-1],

        "ema21_rising":
            e21[-1] > e21[-2],

        "rsi_52_to_70":
            current_rsi is not None
            and 52 <= current_rsi <= 70,

        "macd_histogram_positive":
            hist is not None and hist > 0,

        "volume_confirmation":
            volumes[-1] > avg_vol
    }

    eligible = all(checks.values())

    return {

        "symbol": symbol,

        "price_quote": current_price,

        "ema9": e9[-1],

        "ema21": e21[-1],

        "rsi": current_rsi,

        "macd_histogram": hist,

        "volume": volumes[-1],

        "average_volume_20": avg_vol,

        "checks": checks,

        "eligible": eligible,

        "reason":

            "ALL_ENTRY_RULES_PASSED"

            if eligible

            else "ENTRY_RULES_NOT_MET",

        "last_closed_candle_utc":

            datetime.fromtimestamp(

                int(rows[-1][6]) / 1000,

                timezone.utc

            ).isoformat()
    }


# ============================================================
# MARKET SNAPSHOT
# ============================================================

def get_market_snapshot():

    tickers = api("/api/v3/ticker/24hr")

    prices = api("/api/v3/ticker/price")

    price_map = {

        item["symbol"]:
            safe_float(item["price"])

        for item in prices

    }

    candidates = []

    for ticker in tickers:

        symbol = ticker.get("symbol", "")

        if not symbol.endswith("USDT"):

            continue

        base = symbol[:-4]

        if base in EXCLUDED_BASES:

            continue

        if any(
            word in base
            for word in EXCLUDED_WORDS
        ):

            continue

        volume = safe_float(

            ticker.get("quoteVolume")
        )

        if volume < MIN_QUOTE_VOLUME_USDT:

            continue

        price = price_map.get(symbol, 0)

        if price <= 0:

            continue

        candidates.append({

            "symbol": symbol,

            "price_usdt": price,

            "quote_volume_usdt": volume,

            "change_24h_pct":

                safe_float(
                    ticker.get("priceChangePercent")
                )
        })

    candidates.sort(

        key=lambda item:

            item["quote_volume_usdt"],

        reverse=True
    )

    return candidates[:MAX_COINS]


# ============================================================
# BTC MARKET FILTER
# ============================================================

def btc_is_bearish():

    rows = get_klines("BTCUSDT", 100)

    closes = [

        float(row[4])

        for row in rows

    ]

    e9 = ema(closes, 9)

    e21 = ema(closes, 21)

    hist = macd_histogram(closes)

    bearish = bool(

        e9

        and e21

        and len(e21) >= 2

        and e9[-1] < e21[-1]

        and e21[-1] <= e21[-2]

        and hist is not None

        and hist < 0
    )

    return bearish, {

        "ema9": e9[-1] if e9 else None,

        "ema21": e21[-1] if e21 else None,

        "macd_histogram": hist,

        "ema21_rising":

            bool(

                e21

                and len(e21) >= 2

                and e21[-1] > e21[-2]
            )
    }


# ============================================================
# TRADE HISTORY
# ============================================================

def record_trade(
    state,
    side,
    symbol,
    qty,
    price_usdt,
    rate,
    gross,
    fee,
    pnl,
    reason
):

    state["trades"].append({

        "time": iso(),

        "time_ist":

            now_utc().astimezone(TZ).isoformat(),

        "side": side,

        "symbol": symbol,

        "quantity": qty,

        "price_quote": price_usdt,

        "quote_asset": "USDT",

        "usdt_inr_reference": rate,

        "price_inr_reference":

            price_usdt * rate,

        "gross_inr": gross,

        "fee_inr": fee,

        "realised_pnl_inr": pnl,

        "reason": reason,

        "mode": "PAPER"
    })

    state["trades"] = state["trades"][-500:]


# ============================================================
# PAPER BUY
# ============================================================

def paper_buy(state, signal, fiat):

    if (

        not fiat

        or not fiat.get("available")

        or not fiat.get("buy")

    ):

        return False, "INR_REFERENCE_UNAVAILABLE"

    if state["positions"]:

        return False, "POSITION_ALREADY_OPEN"

    cash = safe_float(

        state.get("cash_inr")
    )

    allocation = cash * POSITION_FRACTION

    rate = safe_float(

        fiat.get("buy")
    )

    price_usdt = safe_float(

        signal.get("price_quote")
    )

    if rate <= 0 or price_usdt <= 0:

        return False, "INVALID_BUY_PRICE_OR_RATE"

    price_inr = price_usdt * rate

    gross = allocation / (1 + FEE_RATE)

    fee = gross * FEE_RATE

    qty = gross / price_inr

    if qty <= 0 or gross + fee > cash:

        return False, "INSUFFICIENT_CASH"

    position = {

        "symbol": signal["symbol"],

        "quantity": qty,

        "original_quantity": qty,

        "entry_price_usdt": price_usdt,

        "entry_usdt_inr": rate,

        "entry_price_inr": price_inr,

        "entry_gross_inr": gross,

        "entry_fee_inr": fee,

        "entry_time": iso(),

        "entry_time_ist":

            now_utc().astimezone(TZ).isoformat(),

        "highest_price_usdt": price_usdt,

        "trailing_active": False,

        "trailing_stop_usdt": None,

        "trailing_stop_inr": None,

        "stop_50_done": False,

        "stop_75_done": False,

        "entry_reason": signal["reason"],

        "inr_conversion_source":
            fiat.get("source"),

        "inr_conversion_date":
            fiat.get("rate_date")
    }

    state["cash_inr"] = cash - gross - fee

    state["total_fees_inr"] += fee

    state["positions"] = [position]

    record_trade(

        state,

        "BUY",

        signal["symbol"],

        qty,

        price_usdt,

        rate,

        gross,

        fee,

        0,

        "MOMENTUM_ENTRY"
    )

    return True, "PAPER_BUY_EXECUTED"


# ============================================================
# PAPER SELL
# ============================================================

def paper_sell(
    state,
    position,
    quantity,
    price_usdt,
    fiat,
    reason
):

    if not fiat or not fiat.get("available"):

        return False

    rate = safe_float(

        (fiat or {}).get("sell")
    )

    if rate <= 0:

        rate = safe_float(

            (fiat or {}).get("mid")
        )

    if rate <= 0:

        return False

    if price_usdt <= 0:

        return False

    current_qty = safe_float(

        position.get("quantity")
    )

    quantity = min(

        safe_float(quantity),

        current_qty
    )

    if quantity <= 0:

        return False

    price_inr = price_usdt * rate

    gross = quantity * price_inr

    fee = gross * FEE_RATE

    original_qty = max(

        safe_float(
            position.get("original_quantity")
        ),

        1e-18
    )

    entry_cost = (

        quantity

        * safe_float(
            position.get("entry_price_inr")
        )
    )

    entry_fee_share = (

        safe_float(
            position.get("entry_fee_inr")
        )

        * quantity

        / original_qty
    )

    pnl = (

        gross

        - fee

        - entry_cost

        - entry_fee_share
    )

    state["cash_inr"] += gross - fee

    state["realised_pnl_inr"] += pnl

    state["total_fees_inr"] += fee

    record_trade(

        state,

        "SELL",

        position["symbol"],

        quantity,

        price_usdt,

        rate,

        gross,

        fee,

        pnl,

        reason
    )

    position["quantity"] = max(

        0,

        current_qty - quantity
    )

    return True


# ============================================================
# POSITION MANAGEMENT
# ============================================================

def manage_position(
    state,
    prices,
    fiat,
    session_ending=False
):

    if not state["positions"]:

        return

    pos = state["positions"][0]

    symbol = pos["symbol"]

    price = safe_float(

        prices.get(symbol)
    )

    if price <= 0:

        return

    # --------------------------------------------------------
    # SESSION SQUARE OFF
    # --------------------------------------------------------

    if session_ending:

        if paper_sell(

            state,

            pos,

            pos["quantity"],

            price,

            fiat,

            "SESSION_END_SQUARE_OFF"

        ):

            state["positions"] = []

        return

    # --------------------------------------------------------
    # PRICE CHANGE
    # --------------------------------------------------------

    entry_usdt = safe_float(

        pos.get("entry_price_usdt")
    )

    if entry_usdt <= 0:

        return

    change_pct = (

        price / entry_usdt - 1

    ) * 100

    # --------------------------------------------------------
    # STOP LOSS 1: -0.50%
    # SELL 50% OF CURRENT QUANTITY
    # --------------------------------------------------------

    if (

        change_pct <= -0.50

        and not pos.get("stop_50_done")

    ):

        qty = pos["quantity"] * 0.50

        if paper_sell(

            state,

            pos,

            qty,

            price,

            fiat,

            "STOP_LOSS_MINUS_0.50"

        ):

            pos["stop_50_done"] = True

    if not state["positions"]:

        return

    # --------------------------------------------------------
    # STOP LOSS 2: -0.75%
    # SELL 50% OF REMAINING QUANTITY
    # --------------------------------------------------------

    if (

        change_pct <= -0.75

        and not pos.get("stop_75_done")

    ):

        qty = pos["quantity"] * 0.50

        if paper_sell(

            state,

            pos,

            qty,

            price,

            fiat,

            "STOP_LOSS_MINUS_0.75"

        ):

            pos["stop_75_done"] = True

    if not state["positions"]:

        return

    # --------------------------------------------------------
    # STOP LOSS 3: -1.00%
    # EXIT ALL REMAINING QUANTITY
    # --------------------------------------------------------

    if change_pct <= -1.00:

        if paper_sell(

            state,

            pos,

            pos["quantity"],

            price,

            fiat,

            "STOP_LOSS_MINUS_1.00"

        ):

            state["positions"] = []

        return

    # --------------------------------------------------------
    # HIGHEST PRICE TRACKING
    # --------------------------------------------------------

    highest = safe_float(

        pos.get("highest_price_usdt"),

        entry_usdt
    )

    if price > highest:

        highest = price

        pos["highest_price_usdt"] = highest

    best_gain = (

        highest / entry_usdt - 1

    ) * 100

    # --------------------------------------------------------
    # TRAILING ACTIVATION AT +0.50%
    # NO PARTIAL SELLING AT ACTIVATION
    # TRAILING DISTANCE 0.50%
    # --------------------------------------------------------

    if best_gain >= 0.50:

        pos["trailing_active"] = True

        pos["trailing_stop_usdt"] = (

            highest * 0.995
        )

        sell_rate = safe_float(

            (fiat or {}).get("sell")
        )

        if sell_rate <= 0:

            sell_rate = safe_float(

                (fiat or {}).get("mid")
            )

        pos["trailing_stop_inr"] = (

            pos["trailing_stop_usdt"] * sell_rate

            if sell_rate > 0

            else None
        )

    # --------------------------------------------------------
    # TAKE PROFIT +3.00%
    # --------------------------------------------------------

    if change_pct >= 3.00:

        if paper_sell(

            state,

            pos,

            pos["quantity"],

            price,

            fiat,

            "TAKE_PROFIT_PLUS_3.00"

        ):

            state["positions"] = []

        return

    # --------------------------------------------------------
    # TRAILING STOP FULL EXIT
    # --------------------------------------------------------

    trail = safe_float(

        pos.get("trailing_stop_usdt")
    )

    if (

        pos.get("trailing_active")

        and trail > 0

        and price <= trail

    ):

        if paper_sell(

            state,

            pos,

            pos["quantity"],

            price,

            fiat,

            "TRAILING_STOP_FULL_EXIT"

        ):

            state["positions"] = []


# ============================================================
# EQUITY
# ============================================================

def calculate_equity(state, prices, fiat):

    cash = safe_float(

        state.get("cash_inr")
    )

    market_value = 0

    unrealised = 0

    rate = safe_float(

        (fiat or {}).get("mid")
    )

    for pos in state["positions"]:

        price = safe_float(

            prices.get(pos["symbol"])
        )

        if price <= 0 or rate <= 0:

            continue

        value = (

            safe_float(pos.get("quantity"))

            * price

            * rate
        )

        estimated_fee = value * FEE_RATE

        entry_cost = (

            safe_float(pos.get("quantity"))

            * safe_float(pos.get("entry_price_inr"))
        )

        entry_fee_share = (

            safe_float(pos.get("entry_fee_inr"))

            * safe_float(pos.get("quantity"))

            / max(

                safe_float(
                    pos.get("original_quantity")
                ),

                1e-18
            )
        )

        market_value += value

        unrealised += (

            value

            - estimated_fee

            - entry_cost

            - entry_fee_share
        )

    return {

        "cash_inr": cash,

        "position_market_value_inr": market_value,

        "equity_inr": cash + market_value,

        "unrealised_pnl_inr": unrealised,

        "realised_pnl_inr":

            safe_float(
                state.get("realised_pnl_inr")
            ),

        "total_fees_inr":

            safe_float(
                state.get("total_fees_inr")
            )
    }


# ============================================================
# MAIN SESSION
# ============================================================

def run_session():

    state = load_state()

    start = now_utc()

    end = start + timedelta(
        hours=SESSION_HOURS
    )

    state["constitution_version"] = "1.0"

    state["bot_status"] = "RUNNING"

    state["session"] = {

        "start_utc": iso(start),

        "end_utc": iso(end),

        "start_ist":
            start.astimezone(TZ).isoformat(),

        "end_ist":
            end.astimezone(TZ).isoformat(),

        "duration_hours": SESSION_HOURS,

        "status": "RUNNING"
    }

    save_state(state)

    print("=" * 55)

    print(
        "BINANCE SPOT LONG-ONLY PAPER BOT STARTED"
    )

    print(
        f"Capital: ₹{state['initial_balance_inr']:.2f}"
    )

    print(
        f"Allocation: {POSITION_FRACTION * 100:.0f}%"
    )

    print(
        f"Session: {SESSION_HOURS} hours"
    )

    print(
        "COIN DATA: BINANCE SPOT"
    )

    print(
        "INR CONVERSION: CURRENCYFREAKS OPEN RATES"
    )

    print(
        "INR RATE: DAILY REFERENCE"
    )

    print(
        "API KEY: NOT REQUIRED"
    )

    print(
        "REAL ORDERS: DISABLED"
    )

    print("=" * 55)

    last_save = 0

    while now_utc() < end:

        try:

            # ------------------------------------------------
            # INR REFERENCE RATE
            # ------------------------------------------------

            fiat = get_fiat_usdt_inr()

            # ------------------------------------------------
            # BINANCE MARKET DATA
            # ------------------------------------------------

            candidates = get_market_snapshot()

            prices = {

                coin["symbol"]: coin["price_usdt"]

                for coin in candidates

            }

            if "BTCUSDT" not in prices:

                btc_price = api(

                    "/api/v3/ticker/price",

                    {"symbol": "BTCUSDT"}
                )

                prices["BTCUSDT"] = safe_float(

                    btc_price["price"]
                )

            # ------------------------------------------------
            # BTC FILTER
            # ------------------------------------------------

            bearish, btc_info = btc_is_bearish()

            watch = []

            signals = []

            # ------------------------------------------------
            # SCAN COINS
            # ------------------------------------------------

            for coin in candidates:

                try:

                    signal = analyze_symbol(

                        coin["symbol"],

                        coin["price_usdt"]
                    )

                    signal["price_inr_reference"] = (

                        coin["price_usdt"] * fiat["mid"]

                        if fiat.get("available")

                        and fiat.get("mid")

                        else None
                    )

                    signal["change_24h_pct"] = (

                        coin["change_24h_pct"]
                    )

                    signal["quote_volume_usdt"] = (

                        coin["quote_volume_usdt"]
                    )

                    signal["btc_market_bearish"] = bearish

                    if (

                        signal.get("eligible")

                        and not bearish

                    ):

                        signals.append(signal)

                    watch.append(signal)

                except Exception as exc:

                    watch.append({

                        "symbol": coin["symbol"],

                        "eligible": False,

                        "reason":

                            "DATA_ERROR: "
                            + str(exc)[:150],

                        "price_quote": coin["price_usdt"],

                        "price_inr_reference": None
                    })

            watch.sort(

                key=lambda item: (

                    bool(item.get("eligible")),

                    safe_float(
                        item.get("quote_volume_usdt")
                    )
                ),

                reverse=True
            )

            state["watchlist"] = watch[:TOP_WATCHLIST]

            # ------------------------------------------------
            # REFRESH OPEN POSITION PRICE
            # ------------------------------------------------

            for pos in state["positions"]:

                try:

                    live = api(

                        "/api/v3/ticker/price",

                        {"symbol": pos["symbol"]}
                    )

                    prices[pos["symbol"]] = safe_float(

                        live["price"]
                    )

                except Exception as exc:

                    print(

                        "POSITION PRICE ERROR:",

                        str(exc)[:150]
                    )

            # ------------------------------------------------
            # MANAGE POSITION
            # ------------------------------------------------

            manage_position(

                state,

                prices,

                fiat,

                session_ending=False
            )

            # ------------------------------------------------
            # ENTRY CONDITIONS
            # ------------------------------------------------

            if (

                not state["positions"]

                and not bearish

                and fiat.get("available")

                and fiat.get("buy")

                and signals

            ):

                signals.sort(

                    key=lambda item:

                        safe_float(
                            item.get("quote_volume_usdt")
                        ),

                    reverse=True
                )

                success, message = paper_buy(

                    state,

                    signals[0],

                    fiat
                )

                print(
                    "BUY STATUS:",
                    message
                )

            # ------------------------------------------------
            # EQUITY
            # ------------------------------------------------

            equity = calculate_equity(

                state,

                prices,

                fiat
            )

            # ------------------------------------------------
            # DASHBOARD DATA
            # ------------------------------------------------

            state["market"] = {

                "source":

                    "Binance Spot Public Market Data",

                "base_url": BASE_URL,

                "btc_market":

                    "BEARISH"
                    if bearish
                    else "NOT_BEARISH",

                "btc_indicators": btc_info,

                "usdt_inr": fiat,

                "inr_conversion_status":

                    fiat.get(
                        "status",
                        "UNAVAILABLE"
                    ),

                "inr_conversion_error":

                    fiat.get("error"),

                "inr_conversion_source":

                    fiat.get("source"),

                "inr_conversion_rate_date":

                    fiat.get("rate_date"),

                "inr_conversion_rate_type":

                    fiat.get("rate_type"),

                "equity": equity,

                "last_market_refresh": iso(),

                "scan_count": len(candidates),

                "buy_signal_count": len(signals),

                "live_prices_usdt": prices,

                "trading_mode": "PAPER_ONLY"
            }

            state["last_update"] = iso()

            state["bot_status"] = "RUNNING"

            state["errors"] = []

            if time.time() - last_save >= SAVE_INTERVAL:

                save_state(state)

                last_save = time.time()

            print(

                f"{iso()} | "

                f"scan={len(candidates)} "

                f"signals={len(signals)} "

                f"positions={len(state['positions'])} "

                f"INR={fiat.get('status')} "

                f"RATE={fiat.get('mid')} "

                f"RATE_DATE={fiat.get('rate_date')}"

            )

            if fiat.get("error"):

                print(

                    "INR API DETAIL:",

                    fiat["error"]
                )

            save_state(state)

        except Exception as exc:

            error_text = (

                type(exc).__name__

                + ": "

                + str(exc)
            )

            state["bot_status"] = "DATA_ERROR"

            state["errors"] = [

                error_text[:500]

            ]

            state["last_update"] = iso()

            save_state(state)

            print(

                "LOOP ERROR:",

                repr(exc)
            )

            traceback.print_exc()

        remaining = (

            end - now_utc()

        ).total_seconds()

        if remaining > 0:

            time.sleep(

                min(CHECK_INTERVAL, remaining)
            )

    # ========================================================
    # SESSION END SQUARE OFF
    # ========================================================

    print(
        "SESSION END: STARTING SQUARE OFF"
    )

    state["bot_status"] = "SESSION_END_SQUARE_OFF"

    state["session"]["status"] = "SQUARE_OFF_PENDING"

    save_state(state)

    deadline = time.time() + 300

    while (

        state["positions"]

        and time.time() < deadline

    ):

        try:

            fiat = get_fiat_usdt_inr()

            symbol = state["positions"][0]["symbol"]

            live = api(

                "/api/v3/ticker/price",

                {"symbol": symbol}
            )

            price = safe_float(

                live["price"]
            )

            manage_position(

                state,

                {symbol: price},

                fiat,

                session_ending=True
            )

            save_state(state)

        except Exception as exc:

            state["errors"] = [

                "SQUARE_OFF_ERROR: "
                + str(exc)[:300]

            ]

            save_state(state)

            print(

                "SQUARE OFF ERROR:",

                repr(exc)
            )

        if state["positions"]:

            time.sleep(10)

    # ========================================================
    # FINAL STATUS
    # ========================================================

    if state["positions"]:

        state["session"]["status"] = (

            "SQUARE_OFF_FAILED_CONVERSION_OR_DATA"
        )

        state["bot_status"] = (

            "SESSION_END_SQUARE_OFF_FAILED"
        )

        state["session"]["warning"] = (

            "Position retained because valid price "
            "or INR conversion was unavailable."
        )

    else:

        state["session"]["status"] = (

            "COMPLETED_ALL_POSITIONS_CLOSED"
        )

        state["bot_status"] = "SESSION_COMPLETED"

    state["session"]["actual_end_utc"] = iso()

    state["session"]["actual_end_ist"] = (

        now_utc().astimezone(TZ).isoformat()
    )

    save_state(state)

    print("=" * 55)

    print("SESSION COMPLETE")

    print(state["session"]["status"])

    print("=" * 55)


# ============================================================
# START
# ============================================================

if __name__ == "__main__":

    run_session()