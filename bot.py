import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path
from datetime import datetime, timezone

# =========================================================
# MOMENTUM-ONLY LONG PAPER BOT
# One position | SL 1.5% | TP 4.5% | 30-min loss timeout
# Public market data only. No real orders are ever placed.
# =========================================================

BASE_URL = "https://data-api.binance.vision"
DATA_FILE = Path("data/trading_data.json")

INITIAL_BALANCE_INR = float(os.getenv("INITIAL_BALANCE_INR", "10000"))
USDT_INR = float(os.getenv("USDT_INR", "90"))
FEE_RATE = float(os.getenv("FEE_RATE", "0.001"))
POSITION_FRACTION = float(os.getenv("POSITION_FRACTION", "0.30"))
MAX_OPEN_POSITIONS = 1

INTERVAL = "5m"
MAX_COINS = int(os.getenv("MAX_COINS", "100"))
CHECK_INTERVAL = 1
SCAN_INTERVAL = int(os.getenv("SCAN_INTERVAL", "60"))
LOSS_TIMEOUT_SECONDS = 30 * 60

STOP_LOSS_PCT = 0.015
TAKE_PROFIT_PCT = STOP_LOSS_PCT * 3.0

# Keep BTC market filter active. Portfolio-wide entry pause is not used.
BTC_MARKET_FILTER = True

# Profit lock / trailing protection
TRAILING_ACTIVATION_PCT = 0.010
TRAILING_DISTANCE_PCT = 0.0075
PROFIT_LOCK_LEVELS = [
    (0.010, 0.0025),
    (0.015, 0.0060),
    (0.020, 0.0100),
    (0.025, 0.0150),
]

EXCLUDED = {
    "USDCUSDT", "FDUSDUSDT", "TUSDUSDT", "USDPUSDT",
    "DAIUSDT", "EURUSDT", "BTTCUSDT"
}


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def api_get(path, params=None, timeout=12):
    query = urllib.parse.urlencode(params or {})
    url = BASE_URL + path + (("?" + query) if query else "")
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 PaperTradingBot/1.0"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def money(value):
    return round(float(value or 0), 8)


def load_state():
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    if DATA_FILE.exists():
        try:
            with DATA_FILE.open("r", encoding="utf-8") as f:
                state = json.load(f)
            state.setdefault("cash_inr", INITIAL_BALANCE_INR)
            state.setdefault("realised_pnl_inr", 0.0)
            state.setdefault("total_fees_inr", 0.0)
            state.setdefault("positions", [])
            state.setdefault("trades", [])
            state.setdefault("peak_equity_inr", INITIAL_BALANCE_INR)
            state.setdefault("market_watchlist", [])
            state.setdefault("strategy_stats", {"momentum": {"trades": 0, "realised_pnl_inr": 0}})
            state.setdefault("session_status", "RUNNING")
            state.setdefault("session_started_at", now_iso())
            # Safety: never silently discard previously saved open positions.
            if len(state["positions"]) > 1:
                raise RuntimeError(
                    "Saved data contains more than one open position. "
                    "Resolve old positions in data/trading_data.json before restarting."
                )
            return state
        except RuntimeError:
            raise
        except Exception as exc:
            raise RuntimeError(f"Could not read {DATA_FILE}: {exc}") from exc

    return {
        "cash_inr": INITIAL_BALANCE_INR,
        "realised_pnl_inr": 0.0,
        "total_fees_inr": 0.0,
        "positions": [],
        "trades": [],
        "peak_equity_inr": INITIAL_BALANCE_INR,
        "market_watchlist": [],
        "strategy_stats": {"momentum": {"trades": 0, "realised_pnl_inr": 0.0}},
        "session_status": "RUNNING",
        "session_started_at": now_iso(),
        "last_scan": None,
        "btc_trend": "DATA UNAVAILABLE",
    }


def save_state(state, bot_status="RUNNING", error=None):
    positions = state["positions"]
    unrealised = sum(float(p.get("unrealised_pnl_inr", 0)) for p in positions)
    equity = float(state["cash_inr"]) + sum(
        float(p.get("quantity", 0)) * float(p.get("current_price_usdt", p["entry_price_usdt"])) * USDT_INR
        for p in positions
    )
    # Entry cost is already deducted from cash; equity includes marked position value.
    state["updated_at"] = now_iso()
    state["bot_status"] = bot_status
    state["error"] = error
    state["account"] = {
        "cash_inr": money(state["cash_inr"]),
        "equity_inr": money(equity),
        "total_pnl_inr": money(equity - INITIAL_BALANCE_INR),
        "realised_pnl_inr": money(state["realised_pnl_inr"]),
        "unrealised_pnl_inr": money(unrealised),
        "total_fees_inr": money(state["total_fees_inr"]),
        "peak_equity_inr": money(max(state.get("peak_equity_inr", INITIAL_BALANCE_INR), equity)),
    }
    state["peak_equity_inr"] = state["account"]["peak_equity_inr"]
    state["config"] = {
        "initial_balance_inr": INITIAL_BALANCE_INR,
        "max_open_positions": MAX_OPEN_POSITIONS,
        "stop_loss_pct": STOP_LOSS_PCT * 100,
        "take_profit_pct": TAKE_PROFIT_PCT * 100,
        "loss_timeout_minutes": 30,
        "profit_shield": True,
        "btc_market_filter": BTC_MARKET_FILTER,
        "strategy": "MOMENTUM",
        "paper_trading": True,
        "short_enabled": False,
    }
    state["market"] = {"btc_trend": state.get("btc_trend", "DATA UNAVAILABLE")}
    tmp = DATA_FILE.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    tmp.replace(DATA_FILE)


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
    return 100 - (100 / (1 + rs))


def macd_histogram(values):
    if len(values) < 35:
        return None
    fast = []
    slow = []
    for end in range(1, len(values) + 1):
        fast.append(ema(values[:end], 12))
        slow.append(ema(values[:end], 26))
    macd_line = [a - b for a, b in zip(fast, slow) if a is not None and b is not None]
    if len(macd_line) < 9:
        return None
    signal = ema(macd_line, 9)
    return macd_line[-1] - signal if signal is not None else None


def get_closed_candles(symbol, limit=100):
    rows = api_get("/api/v3/klines", {
        "symbol": symbol, "interval": INTERVAL, "limit": limit
    })
    # Drop the currently forming candle.
    rows = rows[:-1]
    closes = [float(row[4]) for row in rows]
    volumes = [float(row[5]) for row in rows]
    return rows, closes, volumes


def analyze_symbol(symbol):
    rows, closes, volumes = get_closed_candles(symbol)
    if len(closes) < 35:
        return None
    e9 = ema(closes, 9)
    e21 = ema(closes, 21)
    previous_e21 = ema(closes[:-1], 21)
    r = rsi(closes, 14)
    macd = macd_histogram(closes)
    avg_volume = sum(volumes[-21:-1]) / 20
    volume_ok = volumes[-1] > avg_volume
    bullish = bool(e9 and e21 and e9 > e21 and previous_e21 and e21 > previous_e21)
    momentum = bool(
        bullish and r is not None and 52 <= r <= 70
        and macd is not None and macd > 0 and volume_ok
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


def get_top_symbols():
    tickers = api_get("/api/v3/ticker/24hr")
    eligible = []
    for t in tickers:
        symbol = t.get("symbol", "")
        if not symbol.endswith("USDT") or symbol in EXCLUDED:
            continue
        if any(tag in symbol for tag in ("UPUSDT", "DOWNUSDT", "BULLUSDT", "BEARUSDT")):
            continue
        try:
            quote_volume = float(t.get("quoteVolume", 0))
            price = float(t.get("lastPrice", 0))
        except (TypeError, ValueError):
            continue
        if quote_volume >= 1_000_000 and price > 0:
            eligible.append((quote_volume, symbol, price))
    eligible.sort(reverse=True)
    symbols = [item[1] for item in eligible[:MAX_COINS]]
    if "BTCUSDT" not in symbols:
        symbols.append("BTCUSDT")
    price_map = {item[1]: item[2] for item in eligible}
    return symbols, price_map


def get_price(symbol):
    data = api_get("/api/v3/ticker/price", {"symbol": symbol}, timeout=8)
    return float(data["price"])


def btc_is_bearish():
    try:
        metrics = analyze_symbol("BTCUSDT")
        if not metrics:
            return False, "DATA UNAVAILABLE"
        bearish = (
            metrics["ema9"] < metrics["ema21"]
            and metrics["macd"] is not None
            and metrics["macd"] < 0
        )
        return bearish, "BEARISH" if bearish else ("BULLISH" if metrics["bullish"] else "SIDEWAYS")
    except Exception:
        return False, "DATA UNAVAILABLE"


def open_position(state, symbol, metrics):
    if state["positions"]:
        return
    if BTC_MARKET_FILTER and state.get("btc_trend") == "BEARISH":
        return

    entry = float(metrics["price"])
    budget = min(
        float(state["cash_inr"]),
        INITIAL_BALANCE_INR * POSITION_FRACTION
    )
    if budget < 100:
        return

    fee = budget * FEE_RATE
    principal = budget - fee
    quantity = principal / (entry * USDT_INR)
    if quantity <= 0:
        return

    state["cash_inr"] -= budget
    state["total_fees_inr"] += fee
    state["positions"] = [{
        "symbol": symbol,
        "strategy": "MOMENTUM",
        "side": "LONG",
        "entry_time": now_iso(),
        "entry_timestamp": time.time(),
        "entry_price_usdt": entry,
        "entry_price_inr": money(entry * USDT_INR),
        "current_price_usdt": entry,
        "current_price_inr": money(entry * USDT_INR),
        "quantity": quantity,
        "invested_inr": money(principal),
        "entry_fee_inr": money(fee),
        "target_price_inr": money(entry * (1 + TAKE_PROFIT_PCT) * USDT_INR),
        "stop_loss_price_inr": money(entry * (1 - STOP_LOSS_PCT) * USDT_INR),
        "trailing_stop_inr": 0,
        "best_price_usdt": entry,
        "loss_since_ts": None,
        "loss_duration_seconds": 0,
        "profit_shield_active": False,
        "locked_profit_pct": 0,
        "unrealised_pnl_inr": 0,
    }]


def close_position(state, price, reason):
    if not state["positions"]:
        return
    p = state["positions"][0]
    qty = float(p["quantity"])
    entry = float(p["entry_price_usdt"])
    entry_fee = float(p["entry_fee_inr"])
    exit_value = qty * price * USDT_INR
    exit_fee = exit_value * FEE_RATE
    gross_pnl = (price - entry) * qty * USDT_INR
    net_pnl = gross_pnl - entry_fee - exit_fee

    state["cash_inr"] += exit_value - exit_fee
    state["total_fees_inr"] += exit_fee
    state["realised_pnl_inr"] += net_pnl
    stats = state.setdefault("strategy_stats", {}).setdefault(
        "momentum", {"trades": 0, "realised_pnl_inr": 0.0}
    )
    stats["trades"] += 1
    stats["realised_pnl_inr"] += net_pnl

    state.setdefault("trades", []).append({
        "time": now_iso(),
        "symbol": p["symbol"],
        "strategy": "MOMENTUM",
        "side": "LONG",
        "entry_price_inr": money(entry * USDT_INR),
        "exit_price_inr": money(price * USDT_INR),
        "gross_pnl_inr": money(gross_pnl),
        "net_pnl_inr": money(net_pnl),
        "fees_inr": money(entry_fee + exit_fee),
        "reason": reason,
    })
    state["trades"] = state["trades"][-500:]
    state["positions"] = []


def update_open_position(state):
    if not state["positions"]:
        return
    p = state["positions"][0]
    price = get_price(p["symbol"])
    entry = float(p["entry_price_usdt"])
    qty = float(p["quantity"])
    entry_fee = float(p["entry_fee_inr"])
    current_value = qty * price * USDT_INR
    estimated_exit_fee = current_value * FEE_RATE
    net_unrealised = (price - entry) * qty * USDT_INR - entry_fee - estimated_exit_fee

    p["current_price_usdt"] = price
    p["current_price_inr"] = money(price * USDT_INR)
    p["unrealised_pnl_inr"] = money(net_unrealised)

    # Continuous net-loss timer: resets immediately if net PNL is no longer negative.
    if net_unrealised < 0:
        if not p.get("loss_since_ts"):
            p["loss_since_ts"] = time.time()
        p["loss_duration_seconds"] = int(time.time() - float(p["loss_since_ts"]))
    else:
        p["loss_since_ts"] = None
        p["loss_duration_seconds"] = 0

    if p["loss_duration_seconds"] >= LOSS_TIMEOUT_SECONDS:
        close_position(state, price, "30-Minute Continuous Loss Square Off")
        return

    # Highest price and profit lock.
    p["best_price_usdt"] = max(float(p.get("best_price_usdt", entry)), price)
    gain_pct = (p["best_price_usdt"] - entry) / entry
    lock_pct = 0.0
    for activation, lock in PROFIT_LOCK_LEVELS:
        if gain_pct >= activation:
            lock_pct = lock
    p["locked_profit_pct"] = lock_pct * 100
    p["profit_shield_active"] = gain_pct >= TRAILING_ACTIVATION_PCT

    if p["profit_shield_active"]:
        trailing = float(p["best_price_usdt"]) * (1 - TRAILING_DISTANCE_PCT)
        locked = entry * (1 + lock_pct)
        trailing = max(trailing, locked)
        p["trailing_stop_inr"] = money(trailing * USDT_INR)
    else:
        trailing = 0

    stop_price = entry * (1 - STOP_LOSS_PCT)
    target_price = entry * (1 + TAKE_PROFIT_PCT)

    if price <= stop_price:
        close_position(state, price, "Stop Loss")
    elif price >= target_price:
        close_position(state, price, "Take Profit 1:3")
    elif trailing and price <= trailing:
        close_position(state, price, "Profit Shield Trailing Stop")


def scan_market(state):
    symbols, latest_prices = get_top_symbols()
    bullish_list, bearish_list, candidates = [], [], []

    btc_bearish, btc_trend = btc_is_bearish()
    state["btc_trend"] = btc_trend

    for symbol in symbols:
        try:
            metrics = analyze_symbol(symbol)
            if not metrics:
                continue
            item = {
                "symbol": symbol,
                "price": money(metrics["price"] * USDT_INR),
                "price_inr": money(metrics["price"] * USDT_INR),
                "trend": "BULLISH" if metrics["bullish"] else "BEARISH",
            }
            if metrics["bullish"]:
                bullish_list.append(item)
            else:
                bearish_list.append(item)
            if metrics["momentum"]:
                candidates.append((symbol, metrics))
        except Exception as exc:
            print(f"Scan skipped {symbol}: {exc}")

    bullish_list.sort(key=lambda x: x["symbol"])
    bearish_list.sort(key=lambda x: x["symbol"])
    state["market_watchlist"] = bullish_list[:5] + bearish_list[:5]
    state["last_scan"] = now_iso()
    state["last_scan_symbols"] = len(symbols)
    print(
        f"Scan complete. BTC={btc_trend}, Momentum signals={len(candidates)}, "
        f"open={len(state['positions'])}"
    )

    if not state["positions"] and not (BTC_MARKET_FILTER and btc_bearish):
        if candidates:
            # Prefer strongest RSI/MACD momentum; still only one entry.
            candidates.sort(
                key=lambda item: (
                    float(item[1].get("rsi") or 0),
                    float(item[1].get("macd") or 0)
                ),
                reverse=True
            )
            open_position(state, candidates[0][0], candidates[0][1])


def main():
    state = load_state()
    print("Momentum LONG-only paper bot started.")
    print(
        f"Capital ₹{INITIAL_BALANCE_INR:.2f} | Max positions {MAX_OPEN_POSITIONS} | "
        f"SL {STOP_LOSS_PCT*100:.2f}% | TP {TAKE_PROFIT_PCT*100:.2f}%"
    )
    next_scan = 0
    while True:
        try:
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
            save_state(state, "RUNNING", str(exc))
            time.sleep(5)


if __name__ == "__main__":
    main()
