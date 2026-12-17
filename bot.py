import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

# =========================================================
# BINANCE SPOT MOMENTUM LONG-ONLY PAPER BOT
# Coin prices/candles: Binance Spot public market data
# INR conversion: Binance official Fiat reference-price API
# NO P2P advertisement API | NO REAL ORDERS
# =========================================================

SPOT_URL = "https://data-api.binance.vision"
BINANCE_FIAT_URL = "https://www.binance.com"
DATA_FILE = Path("data/trading_data.json")
IST = ZoneInfo("Asia/Kolkata")

INITIAL_BALANCE_INR = float(os.getenv("INITIAL_BALANCE_INR", "10000"))
FEE_RATE = float(os.getenv("FEE_RATE", "0.001"))
POSITION_FRACTION = float(os.getenv("POSITION_FRACTION", "0.90"))
MAX_OPEN_POSITIONS = 1
MAX_COINS = int(os.getenv("MAX_COINS", "100"))
INTERVAL = "5m"
CHECK_INTERVAL = 1
SCAN_INTERVAL = int(os.getenv("SCAN_INTERVAL", "60"))

# Binance Fiat reference quote (not P2P advertisements).
FX_REFRESH_SECONDS = 60
FX_MAX_AGE_SECONDS = 300
USDT_INR = None
USDT_INR_UPDATED_AT = None
USDT_INR_UPDATED_EPOCH = 0
_last_fx_attempt = 0

TAKE_PROFIT_PCT = 0.03
STOP_LOSS_1_PCT = 0.005       # sell 50% at -0.50%
STOP_LOSS_2_PCT = 0.0075      # sell half remaining at -0.75%
STOP_LOSS_FINAL_PCT = 0.01    # sell all remaining at -1.00%
TRAILING_ACTIVATION_PCT = 0.01
TRAILING_DISTANCE_PCT = 0.005
HOLD_TIMEOUT_SECONDS = 2 * 60 * 60
BTC_MARKET_FILTER = True

EXCLUDED = {
    "USDCUSDT", "FDUSDUSDT", "TUSDUSDT", "USDPUSDT",
    "DAIUSDT", "EURUSDT", "BTTCUSDT"
}


# ------------------------- TIME / HTTP -------------------------

def now_iso():
    return datetime.now(timezone.utc).isoformat()


def ist_details():
    dt = datetime.now(IST)
    return {
        "date": dt.strftime("%Y-%m-%d"),
        "time": dt.strftime("%H:%M:%S"),
        "datetime": dt.isoformat()
    }


def http_json(url, params=None, timeout=12, headers=None):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(
        url,
        headers=headers or {"User-Agent": "Mozilla/5.0 BinancePaperBot/1.0"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def spot_get(path, params=None, timeout=12):
    return http_json(SPOT_URL + path, params, timeout)


def money(value):
    return round(float(value or 0), 8)


# ------------------------- INR CONVERSION -------------------------

def fetch_binance_fiat_usdt_inr():
    """
    Binance official Fiat reference quote.
    This is NOT a P2P advertisement list and NOT a Spot USDT/INR trade.
    Binance may return an indicative bestPrice; it can differ from app
    display or an executable conversion quote.
    """
    data = http_json(
        BINANCE_FIAT_URL + "/bapi/fiat/v1/public/fiatpayment/agent/get-price",
        {
            "fiatCurrency": "INR",
            "cryptoCurrency": "USDT",
            "country": "IN",
            "businessType": "BUY"
        },
        timeout=15,
        headers={
            "User-Agent": "Mozilla/5.0",
            "Accept": "application/json",
            "Referer": "https://www.binance.com/"
        }
    )
    payload = data.get("data") or {}
    rate = float(payload.get("bestPrice") or 0)
    if not 50 < rate < 200:
        raise RuntimeError("Binance Fiat API returned an invalid USDT/INR rate")
    return rate


def refresh_usdt_inr_rate(force=False):
    global USDT_INR, USDT_INR_UPDATED_AT
    global USDT_INR_UPDATED_EPOCH, _last_fx_attempt

    now = time.time()
    if not force and now - _last_fx_attempt < FX_REFRESH_SECONDS:
        return USDT_INR

    _last_fx_attempt = now
    try:
        rate = fetch_binance_fiat_usdt_inr()
        USDT_INR = rate
        USDT_INR_UPDATED_AT = now_iso()
        USDT_INR_UPDATED_EPOCH = time.time()
        print(f"BINANCE FIAT USDT/INR REFERENCE: ₹{rate:.4f}")
    except Exception as exc:
        print("BINANCE FIAT INR RATE ERROR:", repr(exc))
        if get_fresh_fx_rate() is None:
            print("INR RATE UNAVAILABLE - NEW BUY BLOCKED")
    return USDT_INR


def get_fresh_fx_rate():
    if USDT_INR is None:
        return None
    if time.time() - USDT_INR_UPDATED_EPOCH > FX_MAX_AGE_SECONDS:
        return None
    return USDT_INR


def require_fresh_fx_rate():
    refresh_usdt_inr_rate()
    rate = get_fresh_fx_rate()
    if rate is None:
        raise RuntimeError("Fresh Binance Fiat INR reference rate unavailable; BUY blocked")
    return rate


def accounting_fx_rate(position=None):
    rate = get_fresh_fx_rate()
    if rate is not None:
        return rate
    if position:
        saved = float(position.get("entry_fx_rate", 0) or 0)
        if saved > 0:
            return saved
    return None


# ------------------------- STATE / DASHBOARD -------------------------

def load_state():
    global USDT_INR, USDT_INR_UPDATED_AT, USDT_INR_UPDATED_EPOCH

    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    if DATA_FILE.exists():
        try:
            with DATA_FILE.open("r", encoding="utf-8") as f:
                state = json.load(f)
        except Exception as exc:
            raise RuntimeError(f"Cannot read {DATA_FILE}: {exc}") from exc

        state.setdefault("cash_inr", INITIAL_BALANCE_INR)
        state.setdefault("realised_pnl_inr", 0.0)
        state.setdefault("total_fees_inr", 0.0)
        state.setdefault("positions", [])
        state.setdefault("trades", [])
        state.setdefault("order_history", [])
        state.setdefault("peak_equity_inr", INITIAL_BALANCE_INR)
        state.setdefault("market_watchlist", [])
        state.setdefault("strategy_stats", {
            "momentum": {"trades": 0, "realised_pnl_inr": 0.0}
        })
        state.setdefault("session_status", "RUNNING")
        state.setdefault("session_started_at", now_iso())

        if len(state["positions"]) > 1:
            raise RuntimeError("More than one open position found; refusing to continue")

        # Restore recent conversion cache only for display/accounting.
        conv = state.get("conversion", {})
        try:
            saved_rate = float(conv.get("usdt_inr") or 0)
            saved_epoch = float(conv.get("updated_at_epoch") or 0)
            if saved_rate > 0 and saved_epoch > 0:
                USDT_INR = saved_rate
                USDT_INR_UPDATED_AT = conv.get("updated_at")
                USDT_INR_UPDATED_EPOCH = saved_epoch
        except (TypeError, ValueError):
            pass

        for p in state["positions"]:
            p.setdefault("original_quantity", p.get("quantity", 0))
            p.setdefault("original_invested_inr", p.get("invested_inr", 0))
            p.setdefault("partial_exit_05_done", False)
            p.setdefault("partial_exit_075_done", False)
            p.setdefault("best_price_usdt", p.get("entry_price_usdt", 0))
            p.setdefault("trailing_stop_usdt", 0)
            p.setdefault("profit_shield_active", False)
            p.setdefault("entry_timestamp", time.time())
            p.setdefault("entry_fx_rate", (
                float(p.get("entry_price_inr", 0)) /
                float(p.get("entry_price_usdt", 1))
            ))
            p.setdefault("entry_time_ist", p.get("entry_time", now_iso()))
        return state

    return {
        "cash_inr": INITIAL_BALANCE_INR,
        "realised_pnl_inr": 0.0,
        "total_fees_inr": 0.0,
        "positions": [],
        "trades": [],
        "order_history": [],
        "peak_equity_inr": INITIAL_BALANCE_INR,
        "market_watchlist": [],
        "strategy_stats": {"momentum": {"trades": 0, "realised_pnl_inr": 0.0}},
        "session_status": "RUNNING",
        "session_started_at": now_iso(),
        "last_scan": None,
        "btc_trend": "DATA UNAVAILABLE"
    }


def save_state(state, bot_status="RUNNING", error=None):
    positions = state["positions"]
    fx = accounting_fx_rate(positions[0] if positions else None)
    position_value = 0.0
    unrealised = 0.0

    for p in positions:
        qty = float(p.get("quantity", 0))
        price = float(p.get("current_price_usdt", p.get("entry_price_usdt", 0)))
        entry = float(p.get("entry_price_usdt", 0))
        entry_fx = float(p.get("entry_fx_rate", fx or 0))
        if fx is not None:
            position_value += qty * price * fx
            gross = qty * (price * fx - entry * entry_fx)
            fees = float(p.get("entry_fee_inr", 0)) + qty * price * fx * FEE_RATE
            unrealised += gross - fees
        else:
            position_value += float(p.get("current_value_inr", p.get("invested_inr", 0)))
            unrealised += float(p.get("unrealised_pnl_inr", 0))

    equity = float(state["cash_inr"]) + position_value
    state["updated_at"] = now_iso()
    state["bot_status"] = bot_status
    state["error"] = error
    state["conversion"] = {
        "usdt_inr": money(USDT_INR) if USDT_INR is not None else None,
        "source": "BINANCE OFFICIAL FIAT REFERENCE API - NOT P2P ADS",
        "updated_at": USDT_INR_UPDATED_AT,
        "updated_at_epoch": USDT_INR_UPDATED_EPOCH,
        "refresh_seconds": FX_REFRESH_SECONDS,
        "max_age_seconds": FX_MAX_AGE_SECONDS,
        "status": "LIVE" if get_fresh_fx_rate() is not None else (
            "CACHED" if USDT_INR is not None else "UNAVAILABLE"
        )
    }
    state["account"] = {
        "cash_inr": money(state["cash_inr"]),
        "equity_inr": money(equity),
        "total_pnl_inr": money(equity - INITIAL_BALANCE_INR),
        "realised_pnl_inr": money(state["realised_pnl_inr"]),
        "unrealised_pnl_inr": money(unrealised),
        "total_fees_inr": money(state["total_fees_inr"]),
        "peak_equity_inr": money(max(state.get("peak_equity_inr", INITIAL_BALANCE_INR), equity))
    }
    state["peak_equity_inr"] = state["account"]["peak_equity_inr"]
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
        "price_source": "BINANCE SPOT",
        "conversion_source": "BINANCE OFFICIAL FIAT REFERENCE API"
    }
    state["market"] = {"btc_trend": state.get("btc_trend", "DATA UNAVAILABLE")}
    tmp = DATA_FILE.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    tmp.replace(DATA_FILE)


# ------------------------- INDICATORS -------------------------

def ema(values, period):
    if len(values) < period:
        return None
    alpha = 2 / (period + 1)
    result = sum(values[:period]) / period
    for value in values[period:]:
        result = alpha * value + (1 - alpha) * result
    return result


def rsi(values, period=14):
    if len(values) < period + 1:
        return None
    gains, losses = [], []
    for i in range(1, period + 1):
        change = values[i] - values[i - 1]
        gains.append(max(change, 0))
        losses.append(max(-change, 0))
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    for i in range(period + 1, len(values)):
        change = values[i] - values[i - 1]
        avg_gain = (avg_gain * (period - 1) + max(change, 0)) / period
        avg_loss = (avg_loss * (period - 1) + max(-change, 0)) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - 100 / (1 + rs)


def macd_histogram(values):
    if len(values) < 35:
        return None
    fast, slow = [], []
    for end in range(1, len(values) + 1):
        fast.append(ema(values[:end], 12))
        slow.append(ema(values[:end], 26))
    line = [a - b for a, b in zip(fast, slow) if a is not None and b is not None]
    if len(line) < 9:
        return None
    signal = ema(line, 9)
    return line[-1] - signal if signal is not None else None


# ------------------------- BINANCE SPOT MARKET DATA -------------------------

def get_closed_candles(symbol, limit=100):
    rows = spot_get("/api/v3/klines", {"symbol": symbol, "interval": INTERVAL, "limit": limit})
    rows = rows[:-1]  # ignore still-forming candle
    closes = [float(row[4]) for row in rows]
    volumes = [float(row[5]) for row in rows]
    return rows, closes, volumes


def get_price(symbol):
    data = spot_get("/api/v3/ticker/price", {"symbol": symbol}, timeout=8)
    return float(data["price"])


def analyze_symbol(symbol):
    _, closes, volumes = get_closed_candles(symbol)
    if len(closes) < 35:
        return None
    e9 = ema(closes, 9)
    e21 = ema(closes, 21)
    previous_e21 = ema(closes[:-1], 21)
    current_rsi = rsi(closes, 14)
    macd = macd_histogram(closes)
    avg_volume = sum(volumes[-21:-1]) / 20
    volume_ok = volumes[-1] > avg_volume
    bullish = bool(e9 is not None and e21 is not None and e9 > e21 and previous_e21 is not None and e21 > previous_e21)
    momentum = bool(
        bullish and current_rsi is not None and 52 <= current_rsi <= 70
        and macd is not None and macd > 0 and volume_ok
    )
    return {
        "price": closes[-1], "ema9": e9, "ema21": e21,
        "rsi": current_rsi, "macd": macd,
        "volume_ok": volume_ok, "bullish": bullish, "momentum": momentum
    }


def get_top_symbols():
    tickers = spot_get("/api/v3/ticker/24hr")
    eligible = []
    for ticker in tickers:
        symbol = ticker.get("symbol", "")
        if not symbol.endswith("USDT") or symbol in EXCLUDED:
            continue
        if any(tag in symbol for tag in ("UPUSDT", "DOWNUSDT", "BULLUSDT", "BEARUSDT")):
            continue
        try:
            quote_volume = float(ticker.get("quoteVolume", 0))
            price = float(ticker.get("lastPrice", 0))
        except (TypeError, ValueError):
            continue
        if quote_volume >= 1_000_000 and price > 0:
            eligible.append((quote_volume, symbol))
    eligible.sort(reverse=True)
    symbols = [item[1] for item in eligible[:MAX_COINS]]
    if "BTCUSDT" not in symbols:
        symbols.append("BTCUSDT")
    return symbols


# ------------------------- BTC FILTER -------------------------

def btc_is_bearish():
    try:
        m = analyze_symbol("BTCUSDT")
        if not m:
            return False, "DATA UNAVAILABLE"
        bearish = m["ema9"] < m["ema21"] and m["macd"] is not None and m["macd"] < 0
        trend = "BEARISH" if bearish else ("BULLISH" if m["bullish"] else "SIDEWAYS")
        return bearish, trend
    except Exception as exc:
        print("BTC filter error:", repr(exc))
        return False, "DATA UNAVAILABLE"


# ------------------------- PAPER ORDER FUNCTIONS -------------------------

def open_position(state, symbol, metrics):
    if state["positions"]:
        return
    if BTC_MARKET_FILTER and state.get("btc_trend") == "BEARISH":
        print("BUY BLOCKED: BTC MARKET FILTER IS BEARISH")
        return
    try:
        fx = require_fresh_fx_rate()
        entry = get_price(symbol)  # live Binance Spot ticker, not candle close
    except Exception as exc:
        print("BUY BLOCKED:", str(exc))
        return

    budget = float(state["cash_inr"]) * POSITION_FRACTION
    if budget < 100:
        print("BUY BLOCKED: insufficient paper cash")
        return
    fee = budget * FEE_RATE
    principal = budget - fee
    qty = principal / (entry * fx)
    if qty <= 0:
        return

    state["cash_inr"] -= budget
    state["total_fees_inr"] += fee
    t = ist_details()
    p = {
        "symbol": symbol, "strategy": "MOMENTUM", "side": "LONG",
        "entry_time": now_iso(), "entry_time_ist": t["datetime"],
        "entry_date_ist": t["date"], "entry_clock_ist": t["time"],
        "entry_timestamp": time.time(),
        "entry_price_usdt": entry, "entry_fx_rate": fx,
        "entry_price_inr": money(entry * fx),
        "current_price_usdt": entry, "current_price_inr": money(entry * fx),
        "current_value_inr": money(qty * entry * fx),
        "quantity": qty, "original_quantity": qty,
        "invested_inr": money(principal), "original_invested_inr": money(principal),
        "entry_fee_inr": money(fee),
        "target_price_inr": money(entry * (1 + TAKE_PROFIT_PCT) * fx),
        "stop_loss_price_inr": money(entry * (1 - STOP_LOSS_FINAL_PCT) * fx),
        "trailing_stop_inr": 0, "trailing_stop_usdt": 0,
        "best_price_usdt": entry, "profit_shield_active": False,
        "locked_profit_pct": 0, "partial_exit_05_done": False,
        "partial_exit_075_done": False, "unrealised_pnl_inr": 0,
        "holding_duration_seconds": 0
    }
    state["positions"] = [p]
    state.setdefault("order_history", []).append({
        "event": "BUY", "symbol": symbol, "side": "LONG", "strategy": "MOMENTUM",
        "time": now_iso(), "date_ist": t["date"], "time_ist": t["time"],
        "datetime_ist": t["datetime"], "price_usdt": money(entry),
        "price_inr": money(entry * fx), "usdt_inr": money(fx),
        "quantity": money(qty), "amount_inr": money(budget),
        "fee_inr": money(fee), "reason": "Momentum Entry"
    })
    state["order_history"] = state["order_history"][-500:]
    print(f"OPEN PAPER LONG {symbol} | Spot={entry} USDT | INR=₹{entry*fx:.4f} | Qty={qty:.8f}")


def sell_quantity(state, p, sell_qty, price, reason):
    current_qty = float(p.get("quantity", 0))
    sell_qty = min(float(sell_qty), current_qty)
    if sell_qty <= 0:
        return
    entry = float(p["entry_price_usdt"])
    entry_fx = float(p.get("entry_fx_rate", 0))
    exit_fx = accounting_fx_rate(p) or entry_fx
    if entry_fx <= 0 or exit_fx <= 0:
        raise RuntimeError("Cannot calculate INR P&L without a valid conversion rate")

    entry_fee_total = float(p.get("entry_fee_inr", 0))
    entry_fee = entry_fee_total * sell_qty / current_qty
    entry_value = sell_qty * entry * entry_fx
    exit_value = sell_qty * price * exit_fx
    exit_fee = exit_value * FEE_RATE
    gross = exit_value - entry_value
    net = gross - entry_fee - exit_fee

    state["cash_inr"] += exit_value - exit_fee
    state["total_fees_inr"] += exit_fee
    state["realised_pnl_inr"] += net
    stats = state.setdefault("strategy_stats", {}).setdefault(
        "momentum", {"trades": 0, "realised_pnl_inr": 0.0}
    )
    stats["realised_pnl_inr"] += net

    p["quantity"] = max(0.0, current_qty - sell_qty)
    p["entry_fee_inr"] = money(max(0.0, entry_fee_total - entry_fee))
    p["remaining_invested_inr"] = money(
        float(p.get("original_invested_inr", 0)) *
        (p["quantity"] / float(p.get("original_quantity", 1) or 1))
    )

    t = ist_details()
    record = {
        "time": now_iso(), "date_ist": t["date"], "time_ist": t["time"],
        "datetime_ist": t["datetime"], "symbol": p["symbol"],
        "strategy": "MOMENTUM", "side": "LONG",
        "entry_price_inr": money(entry * entry_fx),
        "exit_price_inr": money(price * exit_fx),
        "entry_fx_rate": money(entry_fx), "exit_fx_rate": money(exit_fx),
        "quantity_sold": money(sell_qty), "gross_pnl_inr": money(gross),
        "net_pnl_inr": money(net), "fees_inr": money(entry_fee + exit_fee),
        "reason": reason, "remaining_quantity": money(p["quantity"])
    }
    state.setdefault("trades", []).append(record)
    state["trades"] = state["trades"][-500:]
    state.setdefault("order_history", []).append({
        "event": "SELL", "symbol": p["symbol"], "side": "LONG",
        "strategy": "MOMENTUM", "time": now_iso(),
        "date_ist": t["date"], "time_ist": t["time"], "datetime_ist": t["datetime"],
        "price_usdt": money(price), "price_inr": money(price * exit_fx),
        "usdt_inr": money(exit_fx), "quantity": money(sell_qty),
        "amount_inr": money(exit_value), "fee_inr": money(exit_fee),
        "net_pnl_inr": money(net), "reason": reason,
        "remaining_quantity": money(p["quantity"])
    })
    state["order_history"] = state["order_history"][-500:]
    print(f"PAPER SELL {p['symbol']} | {reason} | Qty={sell_qty:.8f} | Net P&L ₹{net:.2f}")


def close_position(state, price, reason):
    if not state["positions"]:
        return
    p = state["positions"][0]
    if float(p.get("quantity", 0)) > 0:
        sell_quantity(state, p, p["quantity"], price, reason)
    stats = state.setdefault("strategy_stats", {}).setdefault(
        "momentum", {"trades": 0, "realised_pnl_inr": 0.0}
    )
    stats["trades"] += 1
    print(f"SQUARE OFF {p['symbol']} | {reason}")
    state["positions"] = []


def update_open_position(state):
    if not state["positions"]:
        return
    p = state["positions"][0]
    refresh_usdt_inr_rate()
    price = get_price(p["symbol"])  # live Binance Spot ticker
    entry = float(p["entry_price_usdt"])
    qty = float(p["quantity"])
    if qty <= 0:
        state["positions"] = []
        return
    fx = accounting_fx_rate(p)
    entry_fx = float(p.get("entry_fx_rate", fx or 0))
    if fx is not None:
        value = qty * price * fx
        entry_value = qty * entry * entry_fx
        entry_fee = float(p.get("entry_fee_inr", 0))
        p["current_value_inr"] = money(value)
        p["current_price_inr"] = money(price * fx)
        p["unrealised_pnl_inr"] = money(
            value - entry_value - entry_fee - value * FEE_RATE
        )
    p["current_price_usdt"] = price

    best = max(float(p.get("best_price_usdt", entry)), price)
    p["best_price_usdt"] = best
    active = best >= entry * (1 + TRAILING_ACTIVATION_PCT)
    p["profit_shield_active"] = active
    if active:
        trail = max(
            best * (1 - TRAILING_DISTANCE_PCT),
            float(p.get("trailing_stop_usdt", 0))
        )
        p["trailing_stop_usdt"] = trail
        if fx is not None:
            p["trailing_stop_inr"] = money(trail * fx)
        p["locked_profit_pct"] = money((trail / entry - 1) * 100)

    if price >= entry * (1 + TAKE_PROFIT_PCT):
        close_position(state, price, "Profit Target +3%")
        return

    trail = float(p.get("trailing_stop_usdt", 0))
    if trail > 0 and price <= trail:
        close_position(state, price, "Profit Trailing Stop 0.50%")
        return

    if price <= entry * (1 - STOP_LOSS_1_PCT) and not p.get("partial_exit_05_done"):
        p["partial_exit_05_done"] = True
        sell_quantity(state, p, float(p["original_quantity"]) * 0.50,
                      price, "Step 1 Stop Loss -0.50% SELL 50%")

    if state["positions"] and price <= entry * (1 - STOP_LOSS_2_PCT) and not p.get("partial_exit_075_done"):
        p["partial_exit_075_done"] = True
        sell_quantity(state, p, float(p["quantity"]) * 0.50,
                      price, "Step 2 Stop Loss -0.75% SELL HALF REMAINING")

    if state["positions"] and price <= entry * (1 - STOP_LOSS_FINAL_PCT):
        close_position(state, price, "Final Stop Loss -1.00%")
        return

    held = time.time() - float(p.get("entry_timestamp", time.time()))
    p["holding_duration_seconds"] = int(held)
    if held >= HOLD_TIMEOUT_SECONDS:
        close_position(state, price, "2-Hour Time Exit")


# ------------------------- MARKET SCANNER -------------------------

def scan_market(state):
    refresh_usdt_inr_rate()
    fx = get_fresh_fx_rate()
    symbols = get_top_symbols()
    bullish_list, bearish_list, candidates = [], [], []

    btc_bearish, btc_trend = btc_is_bearish()
    state["btc_trend"] = btc_trend

    for symbol in symbols:
        try:
            m = analyze_symbol(symbol)
            if not m:
                continue
            spot_price = get_price(symbol)
            price_inr = money(spot_price * fx) if fx is not None else None
            item = {
                "symbol": symbol,
                "price": price_inr,
                "price_inr": price_inr,
                "price_usdt": money(spot_price),
                "trend": "BULLISH" if m["bullish"] else "BEARISH"
            }
            (bullish_list if m["bullish"] else bearish_list).append(item)
            if m["momentum"]:
                m["price"] = spot_price
                candidates.append((symbol, m))
        except Exception as exc:
            print(f"Scan skipped {symbol}: {exc}")

    bullish_list.sort(key=lambda x: x["symbol"])
    bearish_list.sort(key=lambda x: x["symbol"])
    state["market_watchlist"] = bullish_list[:5] + bearish_list[:5]
    state["last_scan"] = now_iso()
    state["last_scan_symbols"] = len(symbols)

    print(
        f"Scan complete | BTC={btc_trend} | Momentum signals={len(candidates)} "
        f"| Open={len(state['positions'])} | Binance Fiat USDT/INR={fx}"
    )

    if not state["positions"] and candidates:
        if BTC_MARKET_FILTER and btc_bearish:
            print("NEW BUY BLOCKED: BTC TREND IS BEARISH")
            return
        candidates.sort(
            key=lambda item: (
                float(item[1].get("rsi") or 0),
                float(item[1].get("macd") or 0)
            ),
            reverse=True
        )
        open_position(state, candidates[0][0], candidates[0][1])


# ------------------------- MAIN LOOP -------------------------

def main():
    state = load_state()
    print("Binance Spot LONG-only paper bot started.")
    print(f"Capital ₹{INITIAL_BALANCE_INR:.2f} | Allocation {POSITION_FRACTION*100:.0f}%")
    print("COIN DATA: BINANCE SPOT ONLY")
    print("INR CONVERSION: BINANCE OFFICIAL FIAT REFERENCE API (NO P2P ADS)")
    print("PAPER TRADING ONLY - NO REAL ORDERS")
    print("TP +3% | SL -0.50%: SELL 50% | -0.75%: SELL HALF REMAINING | -1.00%: EXIT ALL")
    print("TRAILING: activates +1%, distance 0.50% | TIME EXIT: 2 hours")

    next_scan = 0
    while True:
        try:
            refresh_usdt_inr_rate()
            if state["positions"]:
                update_open_position(state)
            if time.time() >= next_scan:
                scan_market(state)
                next_scan = time.time() + SCAN_INTERVAL
            save_state(state, "RUNNING")
            time.sleep(CHECK_INTERVAL)
        except KeyboardInterrupt:
            save_state(state, "STOPPED")
            print("Bot stopped by user.")
            break
        except Exception as exc:
            print("Bot loop error:", repr(exc))
            try:
                save_state(state, "RUNNING", str(exc))
            except Exception as save_exc:
                print("State save error:", repr(save_exc))
            time.sleep(5)


if __name__ == "__main__":
    main()
