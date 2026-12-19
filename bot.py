import json
import os
import time
import math
import urllib.request
import urllib.parse
import urllib.error
import traceback
import subprocess

from pathlib import Path
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo


# ============================================================
# BINANCE SPOT LONG-ONLY PAPER BOT
# CONSTITUTION V1.1
# MOMENTUM ONLY
# PAPER TRADING ONLY
#
# BINANCE SPOT PUBLIC MARKET DATA
# BINANCE P2P LIVE INDICATIVE INR ADS
# AUTOMATIC GITHUB JSON PUBLISHING
# NO API KEY REQUIRED
# ============================================================


ROOT = Path(__file__).resolve().parent

DATA_FILE = ROOT / "data" / "trading_data.json"

BASE_URL = "https://data-api.binance.vision"

P2P_URL = "https://p2p.binance.com/bapi/c2c/v2/friendly/c2c/adv/search"

INTERVAL = "5m"

MAX_COINS = int(os.getenv("MAX_COINS", "100"))

MAX_OPEN_POSITIONS = 1

INITIAL_BALANCE_INR = float(
    os.getenv("INITIAL_BALANCE_INR", "10000")
)

POSITION_FRACTION = 0.90

FEE_RATE = 0.001

CHECK_INTERVAL = int(os.getenv("CHECK_INTERVAL", "15"))

SAVE_INTERVAL = int(os.getenv("SAVE_INTERVAL", "30"))

GITHUB_AUTO_PUSH = (
    os.getenv("GITHUB_AUTO_PUSH", "false").lower()
    == "true"
)

GITHUB_PUSH_INTERVAL = int(
    os.getenv("GITHUB_PUSH_INTERVAL", "60")
)

SESSION_HOURS = float(os.getenv("SESSION_HOURS", "5.7"))

MIN_QUOTE_VOLUME_USDT = float(
    os.getenv("MIN_QUOTE_VOLUME_USDT", "1000000")
)

TOP_WATCHLIST = 30

TZ = ZoneInfo("Asia/Kolkata")

CURRENCY_RATE_CACHE_SECONDS = 45

_currency_rate_cache = {
    "data": None,
    "fetched_at": 0
}

last_save = 0
last_github_push = 0


EXCLUDED_BASES = {
    "USDC", "FDUSD", "TUSD", "USDP",
    "DAI", "EUR", "BUSD", "UST",
    "USDE", "USDS", "USDD",
    "AEUR", "EURI", "USDT",
    "USD1", "RLUSD", "BFUSD", "XUSD"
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


def symbol_is_in_cooldown(state, symbol):
    """Return True while a symbol is inside its persisted stop-loss cooldown."""
    cooldowns = state.get("symbol_cooldowns", {})
    if not isinstance(cooldowns, dict):
        return False

    expiry_text = cooldowns.get(symbol)
    if not expiry_text:
        return False

    try:
        expiry = datetime.fromisoformat(str(expiry_text).replace("Z", "+00:00"))
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        return now_utc() < expiry.astimezone(timezone.utc)
    except (TypeError, ValueError):
        # Invalid legacy entries should not permanently block a symbol.
        return False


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

def http_json(url, timeout=15, payload=None):

    data = None
    headers = {
        "User-Agent": "Mozilla/5.0 ConstitutionPaperBot/1.0",
        "Accept": "application/json"
    }
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
        headers["Origin"] = "https://p2p.binance.com"
        headers["Referer"] = "https://p2p.binance.com/"

    req = urllib.request.Request(
        url, data=data, headers=headers,
        method="POST" if data is not None else "GET"
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def api(path, params=None):

    query = urllib.parse.urlencode(params or {})

    url = BASE_URL + path

    if query:
        url += "?" + query

    return http_json(url)


# ============================================================
# INR CONVERSION — LIVE BINANCE P2P PUBLIC ADS
# Our BUY = advertiser SELL; our SELL = advertiser BUY.
# ============================================================

def fetch_p2p_prices(trade_type, trans_amount="1000"):
    payload = {
        "page": 1, "rows": 20, "payTypes": [],
        "asset": "USDT", "fiat": "INR", "tradeType": trade_type,
        "transAmount": trans_amount, "publisherType": None
    }
    response = http_json(P2P_URL, timeout=20, payload=payload)
    if not isinstance(response, dict) or not response.get("success"):
        raise ValueError("BINANCE_P2P_UNSUCCESSFUL_RESPONSE")
    ads = response.get("data")
    if not isinstance(ads, list):
        raise ValueError("BINANCE_P2P_ADS_MISSING")
    prices = []
    for row in ads:
        adv = row.get("adv") or {}
        price = safe_float(adv.get("price"), 0)
        minimum = safe_float(adv.get("minSingleTransAmount"), 0)
        maximum = safe_float(adv.get("maxSingleTransAmount"), float("inf"))
        if price <= 0:
            continue
        if minimum and minimum > safe_float(trans_amount):
            continue
        if maximum and maximum < safe_float(trans_amount):
            continue
        prices.append(price)
    if not prices:
        raise ValueError("NO_ELIGIBLE_BINANCE_P2P_ADS_" + trade_type)
    prices.sort(reverse=(trade_type == "BUY"))
    selected = sorted(prices[:5])
    middle = len(selected) // 2
    reference = selected[middle] if len(selected) % 2 else (selected[middle-1] + selected[middle]) / 2
    return reference, len(prices)


def get_fiat_usdt_inr():
    global _currency_rate_cache
    current_time = time.time()
    cached = _currency_rate_cache.get("data")
    cache_age = current_time - _currency_rate_cache.get("fetched_at", 0)
    if cached and cache_age < CURRENCY_RATE_CACHE_SECONDS:
        result = dict(cached)
        result["cache_used"] = True
        result["cache_age_seconds"] = int(cache_age)
        return result
    try:
        buy_rate, buy_count = fetch_p2p_prices("SELL")
        sell_rate, sell_count = fetch_p2p_prices("BUY")
        if buy_rate <= 0 or sell_rate <= 0:
            raise ValueError("INVALID_BINANCE_P2P_RATE")
        mid_rate = (buy_rate + sell_rate) / 2
        conversion = {
            "buy": buy_rate, "sell": sell_rate, "mid": mid_rate,
            "usdt_inr": mid_rate, "source": "BINANCE P2P PUBLIC ADS",
            "source_url": P2P_URL, "available": True,
            "status": "LIVE_P2P_INDICATIVE",
            "rate_type": "LIVE_P2P_AD_REFERENCE_NOT_SPOT_ORDER_BOOK",
            "reference_order_inr": 1000,
            "buy_ads_count": buy_count, "sell_ads_count": sell_count,
            "buy_quality": "MEDIAN_OF_BEST_5_ELIGIBLE_ADS",
            "sell_quality": "MEDIAN_OF_BEST_5_ELIGIBLE_ADS",
            "fetched_at": iso(),
            "fetched_at_ist": now_utc().astimezone(TZ).isoformat(),
            "cache_used": False, "cache_age_seconds": 0, "error": None
        }
        _currency_rate_cache = {"data": conversion, "fetched_at": current_time}
        return dict(conversion)
    except Exception as exc:
        error = type(exc).__name__ + ": " + str(exc)[:200]
        print("BINANCE P2P ERROR:", error)
        return {
            "buy": None, "sell": None, "mid": None, "usdt_inr": None,
            "source": "BINANCE P2P PUBLIC ADS", "source_url": P2P_URL,
            "available": False, "status": "UNAVAILABLE",
            "rate_type": "LIVE_P2P_AD_REFERENCE",
            "cache_used": False, "error": error, "updated_at": iso()
        }


# ============================================================
# STATE
# ============================================================

def default_state():

    return {

        "schema_version": 2,

        "constitution_version": "1.1",

        "initial_balance_inr": INITIAL_BALANCE_INR,

        "cash_inr": INITIAL_BALANCE_INR,

        "realised_pnl_inr": 0.0,

        "total_fees_inr": 0.0,

        "positions": [],

        "symbol_cooldowns": {},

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
            DATA_FILE.read_text(encoding="utf-8")
        )

        if not isinstance(loaded, dict):
            raise ValueError("STATE IS NOT A JSON OBJECT")

        for key, value in defaults.items():
            loaded.setdefault(key, value)

        if not isinstance(loaded["positions"], list):
            loaded["positions"] = []

        if not isinstance(loaded.get("symbol_cooldowns"), dict):
            loaded["symbol_cooldowns"] = {}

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

        for pos in loaded["positions"]:

            if not isinstance(pos, dict):
                continue

            pos.setdefault(
                "original_quantity",
                safe_float(pos.get("quantity"))
            )

            pos.setdefault("trailing_active", False)

            pos.setdefault("trailing_stop_usdt", None)

            pos.setdefault("trailing_stop_inr", None)

            pos.setdefault("stop_50_done", False)

            pos.setdefault("stop_75_done", False)

            pos.setdefault(
                "highest_price_usdt",
                safe_float(pos.get("entry_price_usdt"))
            )

        return loaded

    except Exception as exc:

        print("STATE LOAD ERROR:", repr(exc))

        raise RuntimeError(
            "Existing trading_data.json could not be loaded. "
            "Fix the JSON before starting a new session."
        ) from exc


# ============================================================
# SAVE JSON
# ============================================================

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
# GITHUB AUTO PUSH
# ============================================================

def git_command(args, timeout=45):

    return subprocess.run(

        ["git"] + args,

        cwd=str(ROOT),

        capture_output=True,

        text=True,

        timeout=timeout
    )


def github_push():

    if not GITHUB_AUTO_PUSH:
        return False

    try:

        check = git_command([
            "rev-parse",
            "--is-inside-work-tree"
        ])

        if check.returncode != 0:
            print("GITHUB ERROR: NOT A GIT REPOSITORY")
            return False

        # Stage only the dashboard JSON.

        add = git_command([
            "add",
            "--",
            "data/trading_data.json"
        ])

        if add.returncode != 0:

            print("GITHUB ADD ERROR:", add.stderr[:500])

            return False

        # Commit only when the JSON changed.

        diff = git_command([
            "diff",
            "--cached",
            "--quiet"
        ])

        if diff.returncode == 1:

            commit = git_command([
                "commit",
                "-m",
                "Automatic paper trading dashboard update"
            ])

            if commit.returncode != 0:

                print(
                    "GITHUB COMMIT ERROR:",
                    commit.stderr[:500]
                )

                return False

            print("GITHUB: JSON COMMITTED")

        elif diff.returncode != 0:

            print(
                "GITHUB DIFF ERROR:",
                diff.stderr[:500]
            )

            return False

        # Synchronize with remote before pushing.

        pull = git_command([
            "pull",
            "--rebase",
            "--autostash",
            "origin",
            "main"
        ])

        if pull.returncode != 0:

            print(
                "GITHUB PULL ERROR:",
                pull.stderr[:500]
            )

            # Abort an incomplete rebase safely.

            git_command(["rebase", "--abort"])

            return False

        # Publish latest commit.

        push = git_command([
            "push",
            "origin",
            "HEAD:main"
        ])

        if push.returncode != 0:

            print(
                "GITHUB PUSH ERROR:",
                push.stderr[:500]
            )

            return False

        print(
            "GITHUB AUTO PUSH SUCCESS:",
            iso()
        )

        return True

    except subprocess.TimeoutExpired:

        print("GITHUB ERROR: COMMAND TIMEOUT")

        return False

    except Exception as exc:

        print("GITHUB ERROR:", repr(exc))

        return False


# ============================================================
# SAVE + AUTO PUSH CONTROLLER
# ============================================================

def publish_state(state, force_push=False):

    global last_save
    global last_github_push

    current = time.time()

    # Save locally only when required.

    if (

        force_push

        or current - last_save >= SAVE_INTERVAL

    ):

        save_state(state)

        last_save = current

        print("JSON LOCAL SAVE:", iso())

    # Push to GitHub on configured interval.

    if not GITHUB_AUTO_PUSH:
        return

    if (

        force_push

        or current - last_github_push >= GITHUB_PUSH_INTERVAL

    ):

        # Save latest state before attempting push.

        save_state(state)

        last_save = current

        success = github_push()

        # Retry after the configured interval if failed.

        if success:
            last_github_push = current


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
            value * k + out[-1] * (1.0 - k)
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
    ema_spread_pct = ((e9[-1] / e21[-1] - 1) * 100) if e21[-1] > 0 else 0
    volume_ratio = (volumes[-1] / avg_vol) if avg_vol > 0 else 0
    rsi_strength = max(0, 1 - abs(current_rsi - 60) / 20) if current_rsi is not None else 0
    momentum_score = (
        max(0, ema_spread_pct) * 10
        + min(volume_ratio, 5) * 2
        + rsi_strength
        + (1 if hist is not None and hist > 0 else 0)
    )

    return {

        "symbol": symbol,

        "price_quote": current_price,

        "ema9": e9[-1],

        "ema21": e21[-1],

        "rsi": current_rsi,

        "macd_histogram": hist,

        "volume": volumes[-1],

        "average_volume_20": avg_vol,
        "volume_ratio": volume_ratio,
        "ema_spread_pct": ema_spread_pct,
        "momentum_score": momentum_score,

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

        item["symbol"]: safe_float(item["price"])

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

        if any(word in base for word in EXCLUDED_WORDS):
            continue

        volume = safe_float(ticker.get("quoteVolume"))

        if volume < MIN_QUOTE_VOLUME_USDT:
            continue

        price = price_map.get(symbol, 0)

        if price <= 0:
            continue

        candidates.append({

            "symbol": symbol,

            "price_usdt": price,

            "quote_volume_usdt": volume,

            "change_24h_pct": safe_float(
                ticker.get("priceChangePercent")
            )
        })

    candidates.sort(
        key=lambda item: item["quote_volume_usdt"],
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

    indicators_valid = bool(
        len(rows) >= 35
        and e9
        and e21
        and len(e21) >= 2
        and hist is not None
    )

    # Fail closed: unknown BTC trend must block new entries.
    bearish = True

    if indicators_valid:
        bearish = bool(
            e9[-1] < e21[-1]
            and e21[-1] <= e21[-2]
            and hist < 0
        )

    return bearish, {
        "status": "VALID" if indicators_valid else "UNAVAILABLE_BLOCKED",
        "ema9": e9[-1] if e9 else None,
        "ema21": e21[-1] if e21 else None,
        "macd_histogram": hist,
        "ema21_rising": bool(
            e21 and len(e21) >= 2 and e21[-1] > e21[-2]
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

        "time_ist": (
            now_utc().astimezone(TZ).isoformat()
        ),

        "side": side,

        "symbol": symbol,

        "quantity": qty,

        "price_quote": price_usdt,

        "quote_asset": "USDT",

        "usdt_inr_reference": rate,

        "price_inr_reference": price_usdt * rate,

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

    symbol = str(signal.get("symbol", ""))
    if symbol and symbol_is_in_cooldown(state, symbol):
        return False, "STOP_LOSS_COOLDOWN_ACTIVE"

    cash = safe_float(state.get("cash_inr"))

    allocation = cash * POSITION_FRACTION

    rate = safe_float(fiat.get("buy"))

    price_usdt = safe_float(signal.get("price_quote"))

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

        "entry_time_ist": (
            now_utc().astimezone(TZ).isoformat()
        ),

        "highest_price_usdt": price_usdt,

        "trailing_active": False,

        "trailing_stop_usdt": None,

        "trailing_stop_inr": None,

        "stop_50_done": False,

        "stop_75_done": False,

        "entry_reason": signal["reason"],

        "inr_conversion_source": fiat.get("source"),

        "inr_conversion_date": fiat.get("rate_date")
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

    rate = safe_float((fiat or {}).get("sell"))

    if rate <= 0:
        rate = safe_float((fiat or {}).get("mid"))

    if rate <= 0 or price_usdt <= 0:
        return False

    current_qty = safe_float(position.get("quantity"))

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
        safe_float(position.get("original_quantity")),
        1e-18
    )

    entry_cost = (
        quantity
        * safe_float(position.get("entry_price_inr"))
    )

    entry_fee_share = (
        safe_float(position.get("entry_fee_inr"))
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

    price = safe_float(prices.get(symbol))

    if price <= 0:
        return

    # SESSION SQUARE OFF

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

    entry_usdt = safe_float(pos.get("entry_price_usdt"))

    if entry_usdt <= 0:
        return

    change_pct = (
        price / entry_usdt - 1
    ) * 100

    # STOP LOSS -0.50%
    # SELL 50% CURRENT QUANTITY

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

    # STOP LOSS -0.75%
    # SELL 50% REMAINING QUANTITY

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

    # STOP LOSS -1.00%
    # EXIT ALL REMAINING QUANTITY

    if change_pct <= -1.00:

        if paper_sell(
            state,
            pos,
            pos["quantity"],
            price,
            fiat,
            "STOP_LOSS_MINUS_1.00"
        ):

            # Block this symbol for 3 hours after a completed stop-loss trade.
            state.setdefault("symbol_cooldowns", {})[symbol] = iso(
                now_utc() + timedelta(hours=3)
            )
            print(
                f"STOP-LOSS COOLDOWN: {symbol} blocked until "
                f"{state['symbol_cooldowns'][symbol]}"
            )
            state["positions"] = []

        return

    # HIGHEST PRICE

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

    # TRAILING ACTIVATION +0.50%
    # TRAILING DISTANCE 0.50%

    if best_gain >= 0.50:

        pos["trailing_active"] = True

        pos["trailing_stop_usdt"] = highest * 0.995

        sell_rate = safe_float((fiat or {}).get("sell"))

        if sell_rate <= 0:
            sell_rate = safe_float((fiat or {}).get("mid"))

        pos["trailing_stop_inr"] = (
            pos["trailing_stop_usdt"] * sell_rate
            if sell_rate > 0
            else None
        )

    # TAKE PROFIT +3.00%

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

    # TRAILING STOP FULL EXIT

    trail = safe_float(pos.get("trailing_stop_usdt"))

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

    cash = safe_float(state.get("cash_inr"))

    market_value = 0

    unrealised = 0

    rate = safe_float((fiat or {}).get("mid"))

    for pos in state["positions"]:

        price = safe_float(prices.get(pos["symbol"]))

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
                safe_float(pos.get("original_quantity")),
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

        "realised_pnl_inr": safe_float(
            state.get("realised_pnl_inr")
        ),

        "total_fees_inr": safe_float(
            state.get("total_fees_inr")
        )
    }


# ============================================================
# MAIN SESSION
# ============================================================

def run_session():

    global last_save
    global last_github_push

    state = load_state()

    start = now_utc()

    end = start + timedelta(hours=SESSION_HOURS)

    state["constitution_version"] = "1.1"

    state["bot_status"] = "RUNNING"

    state["session"] = {

        "start_utc": iso(start),

        "end_utc": iso(end),

        "start_ist": start.astimezone(TZ).isoformat(),

        "end_ist": end.astimezone(TZ).isoformat(),

        "duration_hours": SESSION_HOURS,

        "status": "RUNNING"
    }

    state["last_update"] = iso()

    save_state(state)

    last_save = time.time()

    print("=" * 55)

    print("BINANCE SPOT LONG-ONLY PAPER BOT STARTED")

    print(f"Capital: ₹{state['initial_balance_inr']:.2f}")

    print(f"Allocation: {POSITION_FRACTION * 100:.0f}%")

    print(f"Session: {SESSION_HOURS} hours")

    print("COIN DATA: BINANCE SPOT")

    print("INR CONVERSION: BINANCE P2P PUBLIC ADS")

    print("INR RATE: LIVE INDICATIVE BUY/SELL QUOTES")

    print("API KEY: NOT REQUIRED")

    print("REAL ORDERS: DISABLED")

    print("GITHUB AUTO PUSH:", GITHUB_AUTO_PUSH)

    print("GITHUB PUSH INTERVAL:", GITHUB_PUSH_INTERVAL)

    print("JSON SAVE INTERVAL:", SAVE_INTERVAL)

    print("=" * 55)

    # Initial GitHub publication.

    if GITHUB_AUTO_PUSH:

        publish_state(state, force_push=True)

    while now_utc() < end:

        try:

            # INR REFERENCE RATE

            fiat = get_fiat_usdt_inr()

            # BINANCE MARKET DATA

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

            # BTC FILTER

            bearish, btc_info = btc_is_bearish()

            watch = []

            signals = []

            # SCAN COINS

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

                    if signal.get("eligible") and not bearish:
                        signals.append(signal)

                    watch.append(signal)

                except Exception as exc:

                    watch.append({

                        "symbol": coin["symbol"],

                        "eligible": False,

                        "reason": (
                            "DATA_ERROR: " + str(exc)[:150]
                        ),

                        "price_quote": coin["price_usdt"],

                        "price_inr_reference": None
                    })

            watch.sort(

                key=lambda item: (
                    bool(item.get("eligible")),
                    safe_float(item.get("momentum_score")),
                    safe_float(item.get("quote_volume_usdt"))
                ),

                reverse=True
            )

            state["watchlist"] = watch[:TOP_WATCHLIST]

            # REFRESH OPEN POSITION PRICE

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

            # MANAGE POSITION

            manage_position(
                state,
                prices,
                fiat,
                session_ending=False
            )

            # ENTRY CONDITIONS
            # Filter AFTER position management so a signal generated earlier
            # in this loop cannot immediately re-enter a stopped-out symbol.
            signals = [
                item for item in signals
                if not symbol_is_in_cooldown(state, item.get("symbol"))
            ]

            if (
                not state["positions"]
                and not bearish
                and fiat.get("available")
                and fiat.get("buy")
                and signals
            ):

                # Rank passed signals by momentum strength, not turnover alone.
                signals.sort(
                    key=lambda item: (
                        safe_float(item.get("momentum_score")),
                        safe_float(item.get("quote_volume_usdt"))
                    ),
                    reverse=True
                )

                success, message = paper_buy(
                    state,
                    signals[0],
                    fiat
                )

                print("BUY STATUS:", message)

            # EQUITY

            equity = calculate_equity(
                state,
                prices,
                fiat
            )

            # DASHBOARD DATA

            state["market"] = {

                "source": "Binance Spot Public Market Data",

                "base_url": BASE_URL,

                "btc_market": (
                    "BEARISH" if bearish else "NOT_BEARISH"
                ),

                "btc_indicators": btc_info,

                "usdt_inr": fiat,

                "inr_conversion_status": fiat.get(
                    "status",
                    "UNAVAILABLE"
                ),

                "inr_conversion_error": fiat.get("error"),

                "inr_conversion_source": fiat.get("source"),

                "inr_conversion_rate_date": fiat.get("rate_date"),

                "inr_conversion_rate_type": fiat.get("rate_type"),
                "inr_conversion_buy_ads": fiat.get("buy_ads_count"),
                "inr_conversion_sell_ads": fiat.get("sell_ads_count"),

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

            # SAVE + GITHUB PUSH

            publish_state(state)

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

            print("LOOP ERROR:", repr(exc))

            traceback.print_exc()

            # Even on errors, publish the latest status.

            try:
                publish_state(state)
            except Exception as save_exc:
                print("ERROR STATE SAVE FAILED:", repr(save_exc))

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

    print("SESSION END: STARTING SQUARE OFF")

    state["bot_status"] = "SESSION_END_SQUARE_OFF"

    state["session"]["status"] = "SQUARE_OFF_PENDING"

    state["last_update"] = iso()

    publish_state(state, force_push=True)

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

            price = safe_float(live["price"])

            manage_position(
                state,
                {symbol: price},
                fiat,
                session_ending=True
            )

            state["last_update"] = iso()

            publish_state(state, force_push=True)

        except Exception as exc:

            state["errors"] = [
                "SQUARE_OFF_ERROR: " + str(exc)[:300]
            ]

            print("SQUARE OFF ERROR:", repr(exc))

            publish_state(state)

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

    state["last_update"] = iso()

    publish_state(state, force_push=True)

    print("=" * 55)

    print("SESSION COMPLETE")

    print(state["session"]["status"])

    print("=" * 55)


# ============================================================
# START
# ============================================================

if __name__ == "__main__":

    try:

        run_session()

    except Exception as exc:

        print("FATAL BOT ERROR:", repr(exc))

        traceback.print_exc()

        raise