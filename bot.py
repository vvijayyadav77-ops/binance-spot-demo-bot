import json, os, time, math, urllib.request, urllib.parse, urllib.error
from pathlib import Path
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

# ============================================================
# BINANCE SPOT LONG-ONLY PAPER BOT — CONSTITUTION V1.0
# Public Binance market data only. NO live orders are possible.
# ============================================================

ROOT = Path(__file__).resolve().parent
DATA_FILE = ROOT / "data" / "trading_data.json"
RULES_FILE = ROOT / "RULES.json"

BASE_URL = "https://data-api.binance.vision"
FIAT_URL = "https://www.binance.com/bapi/fiat/v1/public/fiatpayment/agent/get-price"

INTERVAL = "5m"
MAX_COINS = int(os.getenv("MAX_COINS", "100"))
MAX_OPEN_POSITIONS = 1
INITIAL_BALANCE_INR = float(os.getenv("INITIAL_BALANCE_INR", "10000"))
POSITION_FRACTION = 0.90
FEE_RATE = 0.001
CHECK_INTERVAL = int(os.getenv("CHECK_INTERVAL", "30"))
SAVE_INTERVAL = int(os.getenv("SAVE_INTERVAL", "60"))
SESSION_HOURS = float(os.getenv("SESSION_HOURS", "5.7"))
MIN_QUOTE_VOLUME_USDT = float(os.getenv("MIN_QUOTE_VOLUME_USDT", "1000000"))
TOP_WATCHLIST = 30
EXCLUDED_BASES = {
    "USDC", "FDUSD", "TUSD", "USDP", "DAI", "EUR", "BUSD", "UST",
    "USDE", "USDS", "USDD", "AEUR", "EURI", "USDT"
}
EXCLUDED_WORDS = ("UP", "DOWN", "BULL", "BEAR")
TZ = ZoneInfo("Asia/Kolkata")


def now_utc():
    return datetime.now(timezone.utc)


def iso(dt=None):
    return (dt or now_utc()).isoformat()


def http_json(url, timeout=12):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 ConstitutionPaperBot/1.0",
                 "Accept": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def api(path, params=None):
    query = urllib.parse.urlencode(params or {})
    return http_json(BASE_URL + path + ("?" + query if query else ""))


def get_fiat_usdt_inr():
    """
    Binance Fiat public reference quote, NOT a Binance Spot USDTINR pair.
    Returns BUY and SELL indicative quotes separately. No hardcoded fallback.
    """
    common = {"fiatCurrency": "INR", "cryptoCurrency": "USDT", "country": "IN"}
    result = {}
    for side in ("BUY", "SELL"):
        params = dict(common, businessType=side)
        url = FIAT_URL + "?" + urllib.parse.urlencode(params)
        try:
            payload = http_json(url, timeout=10)
            data = payload.get("data") or {}
            value = data.get("bestPrice")
            if value is None:
                continue
            rate = float(value)
            if math.isfinite(rate) and rate > 0:
                result[side.lower()] = rate
        except Exception:
            pass
    if not result:
        return None
    # Mid reference is used for dashboard valuation only. BUY/SELL side rates
    # are separately recorded for transparent entry/exit estimates.
    if "buy" in result and "sell" in result:
        result["mid"] = (result["buy"] + result["sell"]) / 2.0
    else:
        result["mid"] = result.get("buy", result.get("sell"))
    result["source"] = "Binance Fiat public reference quote (indicative)"
    result["is_spot_pair"] = False
    result["updated_at"] = iso()
    return result


def safe_float(value, default=0.0):
    try:
        x = float(value)
        return x if math.isfinite(x) else default
    except Exception:
        return default


def load_state():
    if DATA_FILE.exists():
        try:
            state = json.loads(DATA_FILE.read_text(encoding="utf-8"))
            if isinstance(state, dict):
                return state
        except Exception:
            pass
    return {
        "schema_version": 1,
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


def save_state(state):
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = DATA_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(DATA_FILE)


def ema(values, period):
    if len(values) < period:
        return []
    k = 2.0 / (period + 1.0)
    out = [sum(values[:period]) / period]
    for value in values[period:]:
        out.append(value * k + out[-1] * (1.0 - k))
    return out


def rsi(values, period=14):
    if len(values) < period + 1:
        return None
    gains, losses = [], []
    for i in range(1, period + 1):
        change = values[i] - values[i - 1]
        gains.append(max(change, 0.0))
        losses.append(max(-change, 0.0))
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    for i in range(period + 1, len(values)):
        change = values[i] - values[i - 1]
        avg_gain = (avg_gain * (period - 1) + max(change, 0.0)) / period
        avg_loss = (avg_loss * (period - 1) + max(-change, 0.0)) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def macd_histogram(values):
    e12, e26 = ema(values, 12), ema(values, 26)
    if not e12 or not e26:
        return None
    offset = 26 - 12
    aligned12 = e12[offset:]
    if len(aligned12) < 9:
        return None
    macd_line = [a - b for a, b in zip(aligned12, e26)]
    signal = ema(macd_line, 9)
    if not signal:
        return None
    return macd_line[-1] - signal[-1]


def get_klines(symbol, limit=100):
    rows = api("/api/v3/klines", {"symbol": symbol, "interval": INTERVAL, "limit": limit})
    # Ignore the currently forming candle.
    now_ms = int(time.time() * 1000)
    closed = [r for r in rows if int(r[6]) < now_ms]
    return closed


def analyze_symbol(symbol, current_price):
    rows = get_klines(symbol, 100)
    if len(rows) < 35:
        return {"symbol": symbol, "eligible": False, "reason": "INSUFFICIENT_CANDLES"}
    closes = [float(r[4]) for r in rows]
    volumes = [float(r[5]) for r in rows]
    e9, e21 = ema(closes, 9), ema(closes, 21)
    if len(e9) < 2 or len(e21) < 2:
        return {"symbol": symbol, "eligible": False, "reason": "INDICATOR_DATA_MISSING"}
    ema9_now, ema21_now = e9[-1], e21[-1]
    ema21_prev = e21[-2]
    current_rsi = rsi(closes, 14)
    hist = macd_histogram(closes)
    avg_vol = sum(volumes[-21:-1]) / 20.0
    vol_ok = volumes[-1] > avg_vol
    checks = {
        "ema9_above_ema21": ema9_now > ema21_now,
        "ema21_rising": ema21_now > ema21_prev,
        "rsi_52_to_70": current_rsi is not None and 52.0 <= current_rsi <= 70.0,
        "macd_histogram_positive": hist is not None and hist > 0,
        "volume_confirmation": vol_ok
    }
    passed = all(checks.values())
    return {
        "symbol": symbol,
        "price_quote": current_price,
        "ema9": ema9_now,
        "ema21": ema21_now,
        "rsi": current_rsi,
        "macd_histogram": hist,
        "volume": volumes[-1],
        "average_volume_20": avg_vol,
        "checks": checks,
        "eligible": passed,
        "reason": "ALL_ENTRY_RULES_PASSED" if passed else "ENTRY_RULES_NOT_MET",
        "last_closed_candle_utc": datetime.fromtimestamp(int(rows[-1][6]) / 1000, timezone.utc).isoformat()
    }


def get_market_snapshot():
    tickers = api("/api/v3/ticker/24hr")
    prices = api("/api/v3/ticker/price")
    price_map = {x["symbol"]: safe_float(x["price"]) for x in prices}
    candidates = []
    for t in tickers:
        symbol = t.get("symbol", "")
        if not symbol.endswith("USDT"):
            continue
        base = symbol[:-4]
        if base in EXCLUDED_BASES or any(word in base for word in EXCLUDED_WORDS):
            continue
        if safe_float(t.get("quoteVolume")) < MIN_QUOTE_VOLUME_USDT:
            continue
        price = price_map.get(symbol, 0.0)
        if price <= 0:
            continue
        candidates.append({
            "symbol": symbol,
            "price_usdt": price,
            "quote_volume_usdt": safe_float(t.get("quoteVolume")),
            "change_24h_pct": safe_float(t.get("priceChangePercent"))
        })
    candidates.sort(key=lambda x: x["quote_volume_usdt"], reverse=True)
    return candidates[:MAX_COINS]


def btc_is_bearish():
    rows = get_klines("BTCUSDT", 100)
    closes = [float(r[4]) for r in rows]
    e9, e21 = ema(closes, 9), ema(closes, 21)
    hist = macd_histogram(closes)
    bearish = bool(e9 and e21 and len(e21) >= 2 and
                   e9[-1] < e21[-1] and e21[-1] <= e21[-2] and
                   hist is not None and hist < 0)
    return bearish, {
        "ema9": e9[-1] if e9 else None,
        "ema21": e21[-1] if e21 else None,
        "ema21_rising": bool(e21 and len(e21) >= 2 and e21[-1] > e21[-2]),
        "macd_histogram": hist
    }


def record_trade(state, side, symbol, qty, price_quote, rate, gross_inr, fee_inr, pnl_inr, reason):
    state["trades"].append({
        "time": iso(),
        "side": side,
        "symbol": symbol,
        "quantity": qty,
        "price_quote": price_quote,
        "quote_asset": "USDT",
        "usdt_inr_reference": rate,
        "price_inr_reference": price_quote * rate if rate else None,
        "gross_inr": gross_inr,
        "fee_inr": fee_inr,
        "realised_pnl_inr": pnl_inr,
        "reason": reason,
        "mode": "PAPER"
    })
    state["trades"] = state["trades"][-500:]


def paper_buy(state, signal, fiat):
    if not fiat or not fiat.get("buy") or not fiat.get("mid"):
        return False, "BUY_BLOCKED: BINANCE_INR_REFERENCE_UNAVAILABLE"
    if state["positions"]:
        return False, "BUY_BLOCKED: POSITION_ALREADY_OPEN"
    cash = safe_float(state.get("cash_inr"))
    allocation = cash * POSITION_FRACTION
    rate = fiat["buy"]
    price_usdt = signal["price_quote"]
    price_inr = price_usdt * rate
    if price_inr <= 0:
        return False, "BUY_BLOCKED: INVALID_INR_PRICE"
    gross = allocation / (1.0 + FEE_RATE)
    fee = gross * FEE_RATE
    qty = gross / price_inr
    if qty <= 0 or gross + fee > cash:
        return False, "BUY_BLOCKED: INVALID_QUANTITY_OR_INSUFFICIENT_CASH"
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
        "highest_price_inr": price_inr,
        "trailing_active": False,
        "trailing_stop_inr": None,
        "stop_50_done": False,
        "stop_75_done": False,
        "entry_reason": signal["reason"]
    }
    state["cash_inr"] = cash - gross - fee
    state["total_fees_inr"] = safe_float(state.get("total_fees_inr")) + fee
    state["positions"] = [position]
    record_trade(state, "BUY", signal["symbol"], qty, price_usdt, rate, gross, fee, 0.0, "MOMENTUM_ENTRY")
    return True, "PAPER_BUY_EXECUTED"


def paper_sell(state, position, quantity, price_usdt, fiat, reason):
    rate = (fiat or {}).get("sell") or (fiat or {}).get("mid")
    if not rate or rate <= 0:
        # Do not fabricate INR conversion; position remains open until a valid
        # conversion quote returns. Session will keep retrying square-off.
        return False
    price_inr = price_usdt * rate
    gross = quantity * price_inr
    fee = gross * FEE_RATE
    entry_cost = quantity * position["entry_price_inr"]
    entry_fee_share = position["entry_fee_inr"] * (quantity / max(position.get("original_quantity", position["quantity"]), 1e-18))
    pnl = gross - fee - entry_cost - entry_fee_share
    state["cash_inr"] = safe_float(state.get("cash_inr")) + gross - fee
    state["realised_pnl_inr"] = safe_float(state.get("realised_pnl_inr")) + pnl
    state["total_fees_inr"] = safe_float(state.get("total_fees_inr")) + fee
    record_trade(state, "SELL", position["symbol"], quantity, price_usdt, rate, gross, fee, pnl, reason)
    position["quantity"] = max(0.0, position["quantity"] - quantity)
    # Track original size so entry-fee allocation remains proportional.
    return True


def manage_position(state, prices, fiat, session_ending=False):
    if not state["positions"]:
        return
    pos = state["positions"][0]
    symbol = pos["symbol"]
    price_usdt = prices.get(symbol)
    if not price_usdt or price_usdt <= 0:
        return
    if not fiat or not fiat.get("mid"):
        return
    current_rate = fiat["mid"]
    current_inr = price_usdt * current_rate
    entry = pos["entry_price_inr"]
    if entry <= 0:
        return

    if session_ending:
        if paper_sell(state, pos, pos["quantity"], price_usdt, fiat, "SESSION_END_SQUARE_OFF"):
            state["positions"] = []
        return

    # Stepwise loss exits; thresholds are measured from the original entry.
    loss_pct = (current_inr / entry - 1.0) * 100.0
    # Process loss thresholds in order, even if price gaps through multiple levels.
    if loss_pct <= -0.50 and not pos["stop_50_done"]:
        qty = pos["quantity"] * 0.50
        if paper_sell(state, pos, qty, price_usdt, fiat, "STOP_LOSS_MINUS_0.50_SELL_50_PERCENT"):
            pos["stop_50_done"] = True
        return

    if loss_pct <= -0.75 and not pos["stop_75_done"]:
        qty = pos["quantity"] * 0.50
        if paper_sell(state, pos, qty, price_usdt, fiat, "STOP_LOSS_MINUS_0.75_HALF_REMAINING"):
            pos["stop_75_done"] = True
        return

    if loss_pct <= -1.00:
        if paper_sell(state, pos, pos["quantity"], price_usdt, fiat, "STOP_LOSS_MINUS_1.00_FULL_EXIT"):
            state["positions"] = []
        return

    # Profit trail: never partial-sell on profit.
    if current_inr > safe_float(pos.get("highest_price_inr"), entry):
        pos["highest_price_inr"] = current_inr
    best_gain_pct = (pos["highest_price_inr"] / entry - 1.0) * 100.0
    if best_gain_pct >= 0.50:
        pos["trailing_active"] = True
        pos["trailing_stop_inr"] = pos["highest_price_inr"] * (1.0 - 0.005)

    # Fixed full target has priority if price reaches +3%.
    if loss_pct >= 3.00:
        if paper_sell(state, pos, pos["quantity"], price_usdt, fiat, "TAKE_PROFIT_PLUS_3.00_FULL_EXIT"):
            state["positions"] = []
        return

    trail = pos.get("trailing_stop_inr")
    if pos.get("trailing_active") and trail and current_inr <= trail:
        if paper_sell(state, pos, pos["quantity"], price_usdt, fiat, "TRAILING_STOP_FULL_EXIT"):
            state["positions"] = []


def calculate_equity(state, prices, fiat):
    cash = safe_float(state.get("cash_inr"))
    invested_value = 0.0
    unrealised = 0.0
    for p in state.get("positions", []):
        px = prices.get(p["symbol"])
        if px and fiat and fiat.get("mid"):
            value = p["quantity"] * px * fiat["mid"]
            estimated_exit_fee = value * FEE_RATE
            invested_value += value
            unrealised += value - estimated_exit_fee - p["quantity"] * p["entry_price_inr"] - p["entry_fee_inr"]
    return {
        "cash_inr": cash,
        "position_market_value_inr": invested_value,
        "equity_inr": cash + invested_value,
        "unrealised_pnl_inr": unrealised,
        "realised_pnl_inr": safe_float(state.get("realised_pnl_inr")),
        "total_fees_inr": safe_float(state.get("total_fees_inr"))
    }


def run_session():
    state = load_state()
    start = now_utc()
    end = start + timedelta(hours=SESSION_HOURS)
    state["constitution_version"] = "1.0"
    state["bot_status"] = "RUNNING"
    state["session"] = {
        "start_utc": iso(start),
        "end_utc": iso(end),
        "start_ist": start.astimezone(TZ).isoformat(),
        "end_ist": end.astimezone(TZ).isoformat(),
        "duration_hours": SESSION_HOURS,
        "status": "RUNNING"
    }
    save_state(state)
    print("BINANCE SPOT LONG-ONLY PAPER BOT STARTED")
    print(f"Session duration: {SESSION_HOURS} hours | Capital ₹{state['initial_balance_inr']:.2f}")
    print("REAL ORDERS: DISABLED")

    last_save = 0
    while now_utc() < end:
        try:
            fiat = get_fiat_usdt_inr()
            candidates = get_market_snapshot()
            prices = {c["symbol"]: c["price_usdt"] for c in candidates}
            # Ensure BTC is available for the market regime check.
            if "BTCUSDT" not in prices:
                prices["BTCUSDT"] = safe_float(api("/api/v3/ticker/price", {"symbol": "BTCUSDT"})["price"])

            bearish, btc_info = btc_is_bearish()
            watch = []
            signals = []
            # Scan the highest-volume eligible USDT spot markets.
            for coin in candidates[:MAX_COINS]:
                try:
                    signal = analyze_symbol(coin["symbol"], coin["price_usdt"])
                    signal["price_inr_reference"] = (
                        coin["price_usdt"] * fiat["mid"] if fiat and fiat.get("mid") else None
                    )
                    signal["change_24h_pct"] = coin["change_24h_pct"]
                    signal["quote_volume_usdt"] = coin["quote_volume_usdt"]
                    signal["btc_market_bearish"] = bearish
                    if signal.get("eligible") and not bearish:
                        signals.append(signal)
                    watch.append(signal)
                except Exception as exc:
                    watch.append({"symbol": coin["symbol"], "eligible": False,
                                  "reason": "DATA_ERROR: " + str(exc)[:120],
                                  "price_quote": coin["price_usdt"],
                                  "price_inr_reference": coin["price_usdt"] * fiat["mid"] if fiat and fiat.get("mid") else None})
            watch.sort(key=lambda x: (bool(x.get("eligible")), safe_float(x.get("quote_volume_usdt"))), reverse=True)
            state["watchlist"] = watch[:TOP_WATCHLIST]

            # Current live prices for the open position are refreshed directly.
            for p in state.get("positions", []):
                try:
                    prices[p["symbol"]] = safe_float(api("/api/v3/ticker/price", {"symbol": p["symbol"]})["price"])
                except Exception:
                    pass

            manage_position(state, prices, fiat, session_ending=False)

            # One position maximum. Never enter if INR quote unavailable.
            if not state.get("positions") and not bearish and fiat and fiat.get("buy") and signals:
                # Pick the highest 24h quote-volume signal that passed every rule.
                signals.sort(key=lambda x: safe_float(x.get("quote_volume_usdt")), reverse=True)
                paper_buy(state, signals[0], fiat)

            equity = calculate_equity(state, prices, fiat)
            state["market"] = {
                "source": "Binance Spot Public Market Data",
                "base_url": BASE_URL,
                "btc_market": "BEARISH" if bearish else "NOT_BEARISH",
                "btc_indicators": btc_info,
                "usdt_inr": fiat,
                "inr_conversion_status": "AVAILABLE" if fiat and fiat.get("mid") else "UNAVAILABLE — INR valuation/BUY blocked",
                "equity": equity,
                "last_market_refresh": iso(),
                "scan_count": len(candidates),
                "buy_signal_count": len(signals),
                "live_prices_usdt": prices
            }
            state["last_update"] = iso()
            state["bot_status"] = "RUNNING"
            state["errors"] = []
            if time.time() - last_save >= SAVE_INTERVAL:
                save_state(state)
                last_save = time.time()
            print(f"{iso()} | scan={len(candidates)} signals={len(signals)} "
                  f"positions={len(state['positions'])} INR={'OK' if fiat else 'MISSING'}")
        except Exception as exc:
            state["bot_status"] = "DATA_ERROR"
            state["errors"] = [str(exc)[:500]]
            state["last_update"] = iso()
            save_state(state)
            print("LOOP ERROR:", repr(exc))

        remaining = (end - now_utc()).total_seconds()
        if remaining > 0:
            time.sleep(min(CHECK_INTERVAL, remaining))

    # Session end: repeatedly attempt square-off until either position closes
    # or a finite grace period expires. Never fabricate an INR conversion.
    state["bot_status"] = "SESSION_END_SQUARE_OFF"
    state["session"]["status"] = "SQUARE_OFF_PENDING"
    save_state(state)
    squareoff_deadline = time.time() + 300
    while state.get("positions") and time.time() < squareoff_deadline:
        try:
            fiat = get_fiat_usdt_inr()
            pos_symbol = state["positions"][0]["symbol"]
            live = safe_float(api("/api/v3/ticker/price", {"symbol": pos_symbol})["price"])
            manage_position(state, {pos_symbol: live}, fiat, session_ending=True)
            save_state(state)
        except Exception as exc:
            state["errors"] = ["SESSION SQUARE-OFF RETRY: " + str(exc)[:300]]
        if state.get("positions"):
            time.sleep(10)

    if state.get("positions"):
        # Do not falsely claim square-off. Keep the paper position open and flag it.
        state["session"]["status"] = "SQUARE_OFF_FAILED_CONVERSION_OR_DATA"
        state["bot_status"] = "SESSION_END_SQUARE_OFF_FAILED"
        state["session"]["warning"] = "Open paper position retained because a valid Binance INR conversion/live price was unavailable."
    else:
        state["session"]["status"] = "COMPLETED_ALL_POSITIONS_CLOSED"
        state["bot_status"] = "SESSION_COMPLETED"
    state["session"]["actual_end_utc"] = iso()
    state["session"]["actual_end_ist"] = now_utc().astimezone(TZ).isoformat()
    save_state(state)
    print("SESSION COMPLETE:", state["session"]["status"])


if __name__ == "__main__":
    run_session()
