import json
import time
import urllib.parse
import urllib.request

from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo


# =========================================================
# BINANCE SPOT LONG-ONLY PAPER TRADING BOT
# MOMENTUM STRATEGY
# PAPER TRADING ONLY - NO REAL ORDERS
# =========================================================


# ---------------- CONFIGURATION ----------------

BASE_URL = "https://data-api.binance.vision"

FX_URL = "https://api.frankfurter.dev/v2/rate/USD/INR"

DATA_FILE = Path("data/trading_data.json")

INITIAL_BALANCE_INR = 10000.0

POSITION_FRACTION = 0.90

MAX_OPEN_POSITIONS = 1

INTERVAL = "5m"

CHECK_INTERVAL = 1

SCAN_INTERVAL = 60

MAX_COINS = 100

MIN_24H_VOLUME = 1000000

FEE_RATE = 0.001

TAKE_PROFIT_PCT = 0.03

STOP_1_PCT = -0.005
STOP_2_PCT = -0.0075
STOP_3_PCT = -0.010

TRAILING_ACTIVATION = 0.01

TRAILING_DISTANCE = 0.005

MAX_HOLD_SECONDS = 2 * 60 * 60

FX_REFRESH_SECONDS = 6 * 60 * 60

FX_MAX_AGE_SECONDS = 48 * 60 * 60

IST = ZoneInfo("Asia/Kolkata")


# ---------------- GLOBAL STATE ----------------

state = {}

last_scan_time = 0

last_fx_time = 0

usdt_inr_rate = None

fx_error = None

fx_rate_date = None

fx_fetch_timestamp = None

watchlist = {
    "bullish": [],
    "bearish": []
}


# =========================================================
# TIME FUNCTIONS
# =========================================================

def now_ist():

    return datetime.now(IST)


def timestamp_ist():

    return now_ist().strftime("%Y-%m-%d %H:%M:%S")


def unix_time():

    return time.time()


# =========================================================
# FILE FUNCTIONS
# =========================================================

def save_data():

    DATA_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    temp_file = DATA_FILE.with_suffix(".tmp")

    with open(temp_file, "w", encoding="utf-8") as f:

        json.dump(
            state,
            f,
            indent=2,
            ensure_ascii=False
        )

    temp_file.replace(DATA_FILE)


def load_data():

    global state

    if DATA_FILE.exists():

        try:

            with open(
                DATA_FILE,
                "r",
                encoding="utf-8"
            ) as f:

                state = json.load(f)

        except Exception as e:

            print("DATA FILE ERROR:", e)

            state = {}

    if not state:

        state = {}

    state.setdefault(
        "initial_balance_inr",
        INITIAL_BALANCE_INR
    )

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

    state.setdefault(
        "positions",
        []
    )

    state.setdefault(
        "trades",
        []
    )

    state.setdefault(
        "strategy_stats",
        {}
    )

    state["strategy_stats"].setdefault(
        "momentum",
        {
            "buys": 0,
            "wins": 0,
            "losses": 0,
            "pnl_inr": 0.0
        }
    )

    state["strategy_stats"].pop(
        "bearish",
        None
    )

    state["strategy_stats"].pop(
        "reversal",
        None
    )

    state.setdefault(
        "session_status",
        "RUNNING"
    )

    state.setdefault(
        "bot_status",
        "STARTING"
    )

    state.setdefault(
        "last_update",
        None
    )

    state.setdefault(
        "last_scan",
        None
    )

    state.setdefault(
        "inr_rate",
        None
    )

    state.setdefault(
        "inr_rate_status",
        "UNAVAILABLE"
    )

    state.setdefault(
        "btc_market",
        "UNKNOWN"
    )

    state.setdefault(
        "watchlist",
        watchlist
    )

    save_data()


# =========================================================
# GENERIC HTTP REQUEST
# =========================================================

def http_get(url):

    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0",
            "Accept": "application/json"
        }
    )

    with urllib.request.urlopen(
        request,
        timeout=15
    ) as response:

        raw = response.read().decode("utf-8")

        return json.loads(raw)


# =========================================================
# BINANCE SPOT API
# =========================================================

def api_get(endpoint, params=None):

    if params is None:

        params = {}

    query = urllib.parse.urlencode(params)

    url = BASE_URL + endpoint

    if query:

        url += "?" + query

    return http_get(url)


# =========================================================
# INR CONVERSION - FRANKFURTER
# =========================================================

def refresh_inr_rate():

    global usdt_inr_rate
    global last_fx_time
    global fx_error
    global fx_rate_date
    global fx_fetch_timestamp

    if (
        usdt_inr_rate is not None
        and unix_time() - last_fx_time < FX_REFRESH_SECONDS
    ):

        return True

    try:

        data = http_get(FX_URL)

        rate = float(data["rate"])

        if rate <= 0:

            raise RuntimeError(
                "Invalid USD/INR reference rate"
            )

        if data.get("base") != "USD":

            raise RuntimeError(
                "Unexpected FX base currency"
            )

        if data.get("quote") != "INR":

            raise RuntimeError(
                "Unexpected FX quote currency"
            )

        usdt_inr_rate = rate

        fx_rate_date = data.get("date")

        fx_fetch_timestamp = timestamp_ist()

        last_fx_time = unix_time()

        fx_error = None

        state["inr_rate"] = rate

        state["inr_rate_date"] = fx_rate_date

        state["inr_rate_status"] = (
            "FRANKFURTER USD/INR REFERENCE"
        )

        print(
            f"USD/INR REFERENCE RATE: ₹{rate:.4f}"
        )

        print(
            f"FX RATE DATE: {fx_rate_date}"
        )

        save_data()

        return True

    except Exception as e:

        fx_error = str(e)

        print(
            "INR RATE ERROR:",
            repr(e)
        )

        # Keep a previously fetched rate only
        # while it remains within the allowed age.

        if (
            usdt_inr_rate is not None
            and unix_time() - last_fx_time
            <= FX_MAX_AGE_SECONDS
        ):

            state["inr_rate_status"] = (
                "USING CACHED REFERENCE RATE"
            )

            return True

        state["inr_rate_status"] = "UNAVAILABLE"

        state["inr_rate"] = None

        usdt_inr_rate = None

        save_data()

        return False


# =========================================================
# PRICE CONVERSION
# =========================================================

def usdt_to_inr(value):

    if usdt_inr_rate is None:

        raise RuntimeError(
            "INR conversion rate unavailable"
        )

    return float(value) * usdt_inr_rate


# =========================================================
# MARKET DATA
# =========================================================

def get_klines(symbol, limit=100):

    return api_get(
        "/api/v3/klines",
        {
            "symbol": symbol,
            "interval": INTERVAL,
            "limit": limit
        }
    )


def get_all_tickers():

    return api_get(
        "/api/v3/ticker/24hr"
    )


def get_symbol_price(symbol):

    data = api_get(
        "/api/v3/ticker/price",
        {
            "symbol": symbol
        }
    )

    return float(data["price"])


# =========================================================
# TECHNICAL INDICATORS
# =========================================================

def ema(values, period):

    if len(values) < period:

        return None

    multiplier = 2 / (period + 1)

    result = sum(values[:period]) / period

    for value in values[period:]:

        result = (
            value * multiplier
            + result * (1 - multiplier)
        )

    return result


def calculate_rsi(values, period=14):

    if len(values) < period + 1:

        return None

    gains = []

    losses = []

    for i in range(1, len(values)):

        change = values[i] - values[i - 1]

        if change > 0:

            gains.append(change)

            losses.append(0)

        else:

            gains.append(0)

            losses.append(abs(change))

    avg_gain = sum(gains[-period:]) / period

    avg_loss = sum(losses[-period:]) / period

    if avg_loss == 0:

        return 100.0

    rs = avg_gain / avg_loss

    return 100 - (100 / (1 + rs))


def calculate_macd(values):

    if len(values) < 35:

        return None, None

    macd_values = []

    for i in range(1, len(values) + 1):

        current = values[:i]

        if len(current) < 26:

            continue

        fast = ema(current, 12)

        slow = ema(current, 26)

        if fast is not None and slow is not None:

            macd_values.append(
                fast - slow
            )

    if len(macd_values) < 10:

        return None, None

    signal = ema(
        macd_values,
        9
    )

    return macd_values[-1], signal


# =========================================================
# CANDLE ANALYSIS
# =========================================================

def analyze_symbol(symbol):

    try:

        candles = get_klines(symbol, 100)

        if len(candles) < 50:

            return None

        # Ignore currently forming candle.

        closed = candles[:-1]

        closes = [
            float(candle[4])
            for candle in closed
        ]

        volumes = [
            float(candle[5])
            for candle in closed
        ]

        price = closes[-1]

        ema9 = ema(
            closes[-30:],
            9
        )

        ema21 = ema(
            closes[-40:],
            21
        )

        previous_ema21 = ema(
            closes[-41:-1],
            21
        )

        rsi = calculate_rsi(closes)

        macd, signal = calculate_macd(closes)

        if None in (
            ema9,
            ema21,
            previous_ema21,
            rsi,
            macd,
            signal
        ):

            return None

        average_volume = (
            sum(volumes[-21:-1]) / 20
        )

        current_volume = volumes[-1]

        volume_confirmed = (
            current_volume > average_volume
        )

        bullish = (
            ema9 > ema21
            and ema21 > previous_ema21
            and 52 <= rsi <= 70
            and macd > signal
            and volume_confirmed
        )

        bearish = (
            ema9 < ema21
            and ema21 < previous_ema21
            and macd < signal
        )

        return {

            "symbol": symbol,

            "price_usdt": price,

            "ema9": ema9,

            "ema21": ema21,

            "rsi": rsi,

            "macd": macd,

            "signal": signal,

            "volume_confirmed": volume_confirmed,

            "bullish": bullish,

            "bearish": bearish

        }

    except Exception as e:

        print(
            f"ANALYSIS ERROR {symbol}: {e}"
        )

        return None


# =========================================================
# BTC MARKET FILTER
# =========================================================

def check_btc_market():

    result = analyze_symbol("BTCUSDT")

    if result is None:

        state["btc_market"] = "DATA UNAVAILABLE"

        return False

    if result["bearish"]:

        state["btc_market"] = "BEARISH"

        return False

    state["btc_market"] = "BULLISH / NEUTRAL"

    return True


# =========================================================
# COIN SCANNER
# =========================================================

def scan_market():

    global watchlist

    print(
        "Scanning Binance Spot USDT coins..."
    )

    bullish_coins = []

    bearish_coins = []

    try:

        tickers = get_all_tickers()

        candidates = []

        excluded = (

            "USDCUSDT",
            "FDUSDUSDT",
            "TUSDUSDT",
            "USDPUSDT",
            "DAIUSDT",
            "EURUSDT",
            "BTTCUSDT"

        )

        for ticker in tickers:

            symbol = ticker.get(
                "symbol",
                ""
            )

            if not symbol.endswith("USDT"):

                continue

            if symbol in excluded:

                continue

            if any(
                word in symbol
                for word in (
                    "UPUSDT",
                    "DOWNUSDT",
                    "BULLUSDT",
                    "BEARUSDT"
                )
            ):

                continue

            try:

                volume = float(
                    ticker.get(
                        "quoteVolume",
                        0
                    )
                )

            except Exception:

                continue

            if volume < MIN_24H_VOLUME:

                continue

            candidates.append(
                (symbol, volume)
            )

        candidates.sort(
            key=lambda x: x[1],
            reverse=True
        )

        candidates = candidates[:MAX_COINS]

        for symbol, volume in candidates:

            result = analyze_symbol(symbol)

            if result is None:

                continue

            result["volume_24h"] = volume

            if result["bullish"]:

                bullish_coins.append(result)

            elif result["bearish"]:

                bearish_coins.append(result)

        bullish_coins.sort(
            key=lambda x: x["rsi"],
            reverse=True
        )

        bearish_coins.sort(
            key=lambda x: x["rsi"]
        )

        watchlist = {

            "bullish": bullish_coins[:5],

            "bearish": bearish_coins[:5]

        }

        state["watchlist"] = watchlist

        state["last_scan"] = timestamp_ist()

        print(
            "SCAN COMPLETE:",
            len(bullish_coins),
            "bullish |",
            len(bearish_coins),
            "bearish"
        )

    except Exception as e:

        print(
            "SCAN ERROR:",
            repr(e)
        )


# =========================================================
# ACCOUNT CALCULATIONS
# =========================================================

def get_position_value(position):

    price = position.get(
        "current_price_inr",
        position["entry_price_inr"]
    )

    return (
        position["quantity"] * price
    )


def get_equity():

    total = float(
        state["cash_inr"]
    )

    for position in state["positions"]:

        total += get_position_value(position)

    return total


def get_unrealised_pnl():

    pnl = 0.0

    for position in state["positions"]:

        current_value = get_position_value(
            position
        )

        entry_value = (
            position["quantity"]
            * position["entry_price_inr"]
        )

        pnl += current_value - entry_value

    return pnl


# =========================================================
# BUY FUNCTION
# =========================================================

def buy_coin(symbol):

    if state["positions"]:

        return

    if len(state["positions"]) >= MAX_OPEN_POSITIONS:

        return

    if not refresh_inr_rate():

        print(
            "INR RATE UNAVAILABLE - NEW BUY BLOCKED"
        )

        return

    if not check_btc_market():

        print(
            "BTC MARKET BEARISH - NEW BUY BLOCKED"
        )

        return

    result = analyze_symbol(symbol)

    if result is None:

        return

    if not result["bullish"]:

        return

    price_usdt = result["price_usdt"]

    price_inr = usdt_to_inr(price_usdt)

    available_cash = float(
        state["cash_inr"]
    )

    investment = (
        available_cash * POSITION_FRACTION
    )

    if investment <= 0:

        return

    entry_fee = (
        investment * FEE_RATE
    )

    quantity = (
        investment - entry_fee
    ) / price_inr

    if quantity <= 0:

        return

    state["cash_inr"] -= investment

    state["total_fees_inr"] += entry_fee

    position = {

        "symbol": symbol,

        "side": "LONG",

        "strategy": "MOMENTUM",

        "entry_time": timestamp_ist(),

        "entry_timestamp": unix_time(),

        "entry_price_usdt": price_usdt,

        "entry_price_inr": price_inr,

        "quantity": quantity,

        "initial_quantity": quantity,

        "investment_inr": investment,

        "entry_fee_inr": entry_fee,

        "current_price_inr": price_inr,

        "current_price_usdt": price_usdt,

        "target_price_inr": (
            price_inr * (1 + TAKE_PROFIT_PCT)
        ),

        "stop_loss_price_inr": (
            price_inr * (1 + STOP_3_PCT)
        ),

        "best_price_inr": price_inr,

        "trailing_stop_inr": None,

        "trailing_active": False,

        "stop_1_done": False,

        "stop_2_done": False,

        "profit_shield_active": False

    }

    state["positions"].append(position)

    stats = state["strategy_stats"]["momentum"]

    stats["buys"] += 1

    trade = {

        "type": "BUY",

        "symbol": symbol,

        "strategy": "MOMENTUM",

        "date_time": timestamp_ist(),

        "price_usdt": price_usdt,

        "price_inr": price_inr,

        "quantity": quantity,

        "investment_inr": investment,

        "fee_inr": entry_fee,

        "status": "OPEN"

    }

    state["trades"].append(trade)

    state["bot_status"] = "POSITION OPEN"

    save_data()

    print(
        f"BUY {symbol} | "
        f"₹{price_inr:.6f} | "
        f"Quantity {quantity:.8f}"
    )


# =========================================================
# SELL FUNCTION
# =========================================================

def sell_position(position, sell_fraction, reason):

    if position not in state["positions"]:

        return

    current_quantity = float(
        position["quantity"]
    )

    sell_quantity = (
        current_quantity * sell_fraction
    )

    if sell_quantity <= 0:

        return

    current_price = float(
        position["current_price_inr"]
    )

    entry_price = float(
        position["entry_price_inr"]
    )

    sell_value = (
        sell_quantity * current_price
    )

    sell_fee = (
        sell_value * FEE_RATE
    )

    # Correct proportional entry fee allocation.

    entry_fee_share = (
        position["entry_fee_inr"]
        * sell_quantity
        / current_quantity
    )

    entry_cost = (
        sell_quantity * entry_price
    )

    net_pnl = (
        sell_value
        - sell_fee
        - entry_cost
        - entry_fee_share
    )

    received = (
        sell_value - sell_fee
    )

    state["cash_inr"] += received

    state["realised_pnl_inr"] += net_pnl

    state["total_fees_inr"] += sell_fee

    stats = state["strategy_stats"]["momentum"]

    stats["pnl_inr"] += net_pnl

    if net_pnl >= 0:

        stats["wins"] += 1

    else:

        stats["losses"] += 1

    position["quantity"] -= sell_quantity

    position["entry_fee_inr"] -= entry_fee_share

    trade = {

        "type": "SELL",

        "symbol": position["symbol"],

        "strategy": "MOMENTUM",

        "date_time": timestamp_ist(),

        "price_inr": current_price,

        "price_usdt": position.get(
            "current_price_usdt"
        ),

        "quantity": sell_quantity,

        "sell_value_inr": sell_value,

        "fee_inr": sell_fee,

        "entry_fee_share_inr": entry_fee_share,

        "pnl_inr": net_pnl,

        "reason": reason

    }

    state["trades"].append(trade)

    print(
        f"SELL {position['symbol']} | "
        f"{reason} | "
        f"PnL ₹{net_pnl:.2f}"
    )

    if position["quantity"] <= (
        position["initial_quantity"] * 0.000001
    ):

        position["quantity"] = 0

        state["positions"].remove(position)

        trade["status"] = "CLOSED"

        state["bot_status"] = (
            "WAITING FOR SIGNAL"
        )

    save_data()


# =========================================================
# POSITION MANAGEMENT
# =========================================================

def manage_position(position):

    symbol = position["symbol"]

    try:

        price_usdt = get_symbol_price(symbol)

        price_inr = usdt_to_inr(price_usdt)

    except Exception as e:

        print(
            f"PRICE ERROR {symbol}: {e}"
        )

        return

    position["current_price_usdt"] = price_usdt

    position["current_price_inr"] = price_inr

    entry = position["entry_price_inr"]

    pnl_pct = (
        (price_inr - entry) / entry
    )

    if price_inr > position["best_price_inr"]:

        position["best_price_inr"] = price_inr

    best_price = position["best_price_inr"]

    # TAKE PROFIT +3%

    if pnl_pct >= TAKE_PROFIT_PCT:

        sell_position(
            position,
            1.0,
            "TAKE PROFIT +3%"
        )

        return

    # STOP LOSS -0.50%

    if (
        pnl_pct <= STOP_1_PCT
        and not position["stop_1_done"]
    ):

        position["stop_1_done"] = True

        save_data()

        sell_position(
            position,
            0.50,
            "STOP LOSS -0.50% SELL 50%"
        )

        return

    # STOP LOSS -0.75%

    if (
        pnl_pct <= STOP_2_PCT
        and not position["stop_2_done"]
    ):

        position["stop_2_done"] = True

        save_data()

        sell_position(
            position,
            0.50,
            "STOP LOSS -0.75% SELL HALF REMAINING"
        )

        return

    # STOP LOSS -1.00%

    if pnl_pct <= STOP_3_PCT:

        sell_position(
            position,
            1.0,
            "STOP LOSS -1.00% EXIT ALL"
        )

        return

    # TRAILING STOP

    if pnl_pct >= TRAILING_ACTIVATION:

        position["trailing_active"] = True

        position["profit_shield_active"] = True

        trailing_stop = (
            best_price * (1 - TRAILING_DISTANCE)
        )

        position["trailing_stop_inr"] = trailing_stop

        if price_inr <= trailing_stop:

            sell_position(
                position,
                1.0,
                "TRAILING STOP HIT"
            )

            return

    # TIME EXIT

    holding_time = (
        unix_time()
        - position["entry_timestamp"]
    )

    if holding_time >= MAX_HOLD_SECONDS:

        sell_position(
            position,
            1.0,
            "2 HOUR TIME EXIT"
        )

        return

    save_data()


# =========================================================
# OPEN POSITION UPDATE
# =========================================================

def update_positions():

    for position in list(state["positions"]):

        manage_position(position)


# =========================================================
# ENTRY SCANNER
# =========================================================

def check_buy_signal():

    if state["positions"]:

        return

    if not refresh_inr_rate():

        state["bot_status"] = (
            "INR RATE UNAVAILABLE"
        )

        return

    if not check_btc_market():

        state["bot_status"] = (
            "BTC MARKET BEARISH - BUY BLOCKED"
        )

        return

    bullish = watchlist.get(
        "bullish",
        []
    )

    if not bullish:

        state["bot_status"] = (
            "WAITING FOR MOMENTUM SIGNAL"
        )

        return

    for coin in bullish:

        symbol = coin["symbol"]

        result = analyze_symbol(symbol)

        if result is None:

            continue

        if result["bullish"]:

            buy_coin(symbol)

            if state["positions"]:

                return


# =========================================================
# DASHBOARD DATA
# =========================================================

def update_dashboard():

    positions = []

    for position in state["positions"]:

        current_price = position.get(
            "current_price_inr",
            position["entry_price_inr"]
        )

        entry_price = position["entry_price_inr"]

        pnl_pct = (
            (current_price - entry_price)
            / entry_price
        ) * 100

        current_value = (
            position["quantity"]
            * current_price
        )

        entry_value = (
            position["quantity"]
            * entry_price
        )

        unrealised_pnl = (
            current_value - entry_value
        )

        positions.append({

            **position,

            "pnl_pct": pnl_pct,

            "unrealised_pnl_inr": unrealised_pnl,

            "current_value_inr": current_value

        })

    equity = get_equity()

    state["dashboard"] = {

        "capital_inr": state["initial_balance_inr"],

        "cash_inr": state["cash_inr"],

        "equity_inr": equity,

        "realised_pnl_inr": state["realised_pnl_inr"],

        "unrealised_pnl_inr": get_unrealised_pnl(),

        "total_fees_inr": state["total_fees_inr"],

        "open_positions": len(positions),

        "positions": positions,

        "trades": state["trades"],

        "strategy_stats": state["strategy_stats"],

        "btc_market": state.get("btc_market"),

        "inr_rate": state.get("inr_rate"),

        "inr_rate_date": state.get("inr_rate_date"),

        "inr_rate_status": state.get("inr_rate_status"),

        "fx_error": fx_error,

        "watchlist": state.get("watchlist"),

        "bot_status": state.get("bot_status"),

        "session_status": state.get("session_status"),

        "last_update": timestamp_ist(),

        "paper_trading": True,

        "real_orders_enabled": False,

        "strategy": "MOMENTUM ONLY",

        "trading_side": "LONG ONLY",

        "coin_data_source": "BINANCE SPOT",

        "inr_conversion_source": "FRANKFURTER USD/INR REFERENCE"

    }

    state["last_update"] = timestamp_ist()

    save_data()


# =========================================================
# MAIN BOT
# =========================================================

def run_bot():

    global last_scan_time

    load_data()

    print("\n======================================")

    print(
        "BINANCE SPOT LONG-ONLY PAPER BOT STARTED"
    )

    print("======================================")

    print(
        f"Capital ₹{state['initial_balance_inr']:.2f}"
    )

    print(
        f"Allocation {POSITION_FRACTION * 100:.0f}%"
    )

    print("COIN DATA: BINANCE SPOT ONLY")

    print(
        "INR CONVERSION: FRANKFURTER USD/INR REFERENCE"
    )

    print(
        "USDT ASSUMED APPROXIMATELY EQUAL TO USD"
    )

    print(
        "PAPER TRADING ONLY - NO REAL ORDERS"
    )

    print(
        "TP +3% | SL -0.50%: SELL 50% | "
        "-0.75%: SELL HALF REMAINING | "
        "-1.00%: EXIT ALL"
    )

    print(
        "TRAILING: activates +1%, distance 0.50%"
    )

    print("TIME EXIT: 2 HOURS")

    print("MOMENTUM STRATEGY ONLY")

    print("LONG ONLY")

    print("======================================\n")

    refresh_inr_rate()

    state["session_status"] = "RUNNING"

    state["bot_status"] = "RUNNING"

    save_data()

    while True:

        try:

            refresh_inr_rate()

            if (
                unix_time() - last_scan_time
                >= SCAN_INTERVAL
            ):

                scan_market()

                last_scan_time = unix_time()

            update_positions()

            check_buy_signal()

            update_dashboard()

            time.sleep(CHECK_INTERVAL)

        except KeyboardInterrupt:

            print(
                "BOT STOPPED BY USER"
            )

            state["session_status"] = "STOPPED"

            state["bot_status"] = "STOPPED"

            save_data()

            break

        except Exception as e:

            print(
                "BOT ERROR:",
                repr(e)
            )

            state["bot_status"] = (
                "ERROR: " + str(e)
            )

            save_data()

            time.sleep(5)


# =========================================================
# START
# =========================================================

if __name__ == "__main__":

    run_bot()