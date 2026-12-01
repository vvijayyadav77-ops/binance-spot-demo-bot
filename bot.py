import os, time, hmac, hashlib, json, math, urllib.parse, requests
from datetime import datetime, timezone
from decimal import Decimal, ROUND_DOWN

DEMO_BASE = "https://demo-api.binance.com"
DATA_BASE = "https://data-api.binance.vision"
API_KEY = os.getenv("BINANCE_API_KEY","").strip()
API_SECRET = os.getenv("BINANCE_API_SECRET","").strip()
QUOTE = "USDT"
MAX_COINS = int(os.getenv("MAX_COINS","100"))
MAX_POSITIONS = int(os.getenv("MAX_OPEN_POSITIONS","3"))
INTERVAL = os.getenv("INTERVAL","5m")
SCAN_SECONDS = int(os.getenv("SCAN_SECONDS","60"))
SESSION_HOURS = float(os.getenv("SESSION_HOURS","6"))
POSITION_FRACTION = float(os.getenv("POSITION_FRACTION","0.30"))
STOP_LOSS = float(os.getenv("STOP_LOSS_PCT","0.015"))
TAKE_PROFIT = float(os.getenv("TAKE_PROFIT_PCT","0.03"))
TRAILING_GAP = float(os.getenv("TRAILING_STOP_PCT","0.012"))
FEE_EST = float(os.getenv("FEE_RATE","0.001"))
USDT_INR = float(os.getenv("USDT_INR","90"))
STATE_FILE = "data/trading_data.json"
HTTP = requests.Session()
HTTP.headers.update({"X-MBX-APIKEY": API_KEY})

def now():
    return datetime.now(timezone.utc).isoformat()

def public_get(path, params=None):
    r=HTTP.get(DATA_BASE+path, params=params, timeout=15); r.raise_for_status(); return r.json()

def signed(method, path, params=None):
    if not API_KEY or not API_SECRET: raise RuntimeError("Missing BINANCE_API_KEY or BINANCE_API_SECRET GitHub Secrets")
    p=dict(params or {}); p["timestamp"]=int(time.time()*1000); p["recvWindow"]=5000
    query=urllib.parse.urlencode(p)
    p["signature"]=hmac.new(API_SECRET.encode(), query.encode(), hashlib.sha256).hexdigest()
    r=HTTP.request(method, DEMO_BASE+path, params=p if method in ("GET","DELETE") else None,
                   data=p if method not in ("GET","DELETE") else None, timeout=15)
    if not r.ok: raise RuntimeError(f"Binance API {r.status_code}: {r.text[:500]}")
    return r.json()

def load_state():
    os.makedirs("data",exist_ok=True)
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE) as f: return json.load(f)
        except Exception: pass
    return {"started_at":now(),"trades":[],"positions":{},"events":[],"session_status":"RUNNING"}

def save_state(s):
    s["updated_at"]=now()
    tmp=STATE_FILE+".tmp"
    with open(tmp,"w") as f: json.dump(s,f,indent=2)
    os.replace(tmp,STATE_FILE)

def sma(values,n):
    return sum(values[-n:])/n if len(values)>=n else None

def ema_series(values,n):
    if len(values)<n: return []
    k=2/(n+1); out=[sum(values[:n])/n]
    for x in values[n:]: out.append(x*k+out[-1]*(1-k))
    return out

def rsi(values,n=14):
    if len(values)<n+1:return None
    dif=[values[i]-values[i-1] for i in range(1,len(values))]
    gains=[max(x,0) for x in dif[-n:]]; losses=[max(-x,0) for x in dif[-n:]]
    ag=sum(gains)/n; al=sum(losses)/n
    if al==0:return 100
    return 100-(100/(1+ag/al))

def indicators(symbol):
    k=public_get("/api/v3/klines",{"symbol":symbol,"interval":INTERVAL,"limit":80})
    # Exclude the still-forming candle.
    k=k[:-1]
    closes=[float(x[4]) for x in k]; vols=[float(x[5]) for x in k]
    e9=ema_series(closes,9); e21=ema_series(closes,21)
    if len(e9)<27 or len(e21)<2:return None
    macd_fast=ema_series(closes,12); macd_slow=ema_series(closes,26)
    m=[a-b for a,b in zip(macd_fast[-len(macd_slow):],macd_slow)]
    signal=ema_series(m,9)
    if not signal:return None
    rv=rsi(closes)
    bullish_macd=m[-1]>signal[-1] and m[-1]>0
    vol_ok=len(vols)>=21 and vols[-1]>sma(vols[:-1],20)
    trend=e9[-1]>e21[-1] and e21[-1]>e21[-2]
    return {"price":closes[-1],"ema9":e9[-1],"ema21":e21[-1],"rsi":rv,
            "macd_bull":bullish_macd,"volume_ok":vol_ok,"trend":trend,
            "buy":bool(trend and rv is not None and 52<=rv<=70 and bullish_macd and vol_ok)}

def get_symbols():
    tickers=public_get("/api/v3/ticker/24hr")
    info=public_get("/api/v3/exchangeInfo")
    allowed={x["symbol"] for x in info["symbols"] if x.get("status")=="TRADING" and
             x.get("quoteAsset")==QUOTE and "SPOT" in x.get("permissions",["SPOT"])}
    blocked=("USDCUSDT","FDUSDUSDT","TUSDUSDT","USDPUSDT","DAIUSDT","EURUSDT","BTTCUSDT")
    rows=[]
    for t in tickers:
        sym=t["symbol"]
        if sym in allowed and sym not in blocked and not sym.startswith(("UP","DOWN","BULL","BEAR")):
            q=float(t.get("quoteVolume",0))
            if q>1_000_000: rows.append((sym,q))
    return [x[0] for x in sorted(rows,key=lambda z:z[1],reverse=True)[:MAX_COINS]]

def balances():
    a=signed("GET","/api/v3/account")
    return {x["asset"]:float(x["free"])+float(x["locked"]) for x in a["balances"]}

def symbol_rules(symbol):
    info=public_get("/api/v3/exchangeInfo",{"symbol":symbol})["symbols"][0]
    out={}
    for f in info["filters"]:
        if f["filterType"] in ("LOT_SIZE","MIN_NOTIONAL","NOTIONAL","PRICE_FILTER"):out[f["filterType"]]=f
    return out

def floor_step(value,step):
    d=Decimal(str(value)); st=Decimal(str(step))
    return float((d/st).to_integral_value(rounding=ROUND_DOWN)*st)

def market_buy(symbol, usdt):
    rules=symbol_rules(symbol)
    notional=rules.get("NOTIONAL",rules.get("MIN_NOTIONAL",{}))
    minimum=float(notional.get("minNotional",5))
    if usdt<minimum: raise RuntimeError(f"{symbol}: order amount below minimum {minimum} USDT")
    return signed("POST","/api/v3/order",{"symbol":symbol,"side":"BUY","type":"MARKET","quoteOrderQty":f"{usdt:.8f}"})

def market_sell(symbol, qty):
    rules=symbol_rules(symbol); lot=rules["LOT_SIZE"]
    qty=floor_step(qty,float(lot["stepSize"]))
    if qty<float(lot["minQty"]): raise RuntimeError(f"{symbol}: quantity below minimum")
    return signed("POST","/api/v3/order",{"symbol":symbol,"side":"SELL","type":"MARKET","quantity":f"{qty:.8f}"})

def avg_fill(order):
    fills=order.get("fills",[])
    if fills:
        q=sum(float(x["qty"]) for x in fills); cost=sum(float(x["qty"])*float(x["price"]) for x in fills)
        return cost/q if q else float(order.get("price",0))
    return float(order.get("price",0))

def main():
    state=load_state()
    # Guard: this script is hard-wired to the Binance Spot DEMO host, never live.
    if "demo-api.binance.com" not in DEMO_BASE: raise RuntimeError("Safety guard: non-demo endpoint")
    print("Binance SPOT DEMO bot starting; no live endpoint is configured.")
    print("Checking Demo API credentials...")
    acct=signed("GET","/api/v3/account")
    print("Demo API connected. Trading enabled:",acct.get("canTrade"))
    end=time.time()+SESSION_HOURS*3600
    while time.time()<end:
        try:
            syms=get_symbols()
            bal=balances()
            usdt=bal.get("USDT",0.0)
            prices={}
            for sym in list(state["positions"]):
                try: prices[sym]=float(public_get("/api/v3/ticker/price",{"symbol":sym})["price"])
                except Exception as e: print("Price error",sym,e)
            # Manage exits first
            for sym,pos in list(state["positions"].items()):
                price=prices.get(sym)
                if not price: continue
                pos["highest_price"]=max(float(pos.get("highest_price",pos["entry_price"])),price)
                entry=float(pos["entry_price"])
                reason=None
                if price<=entry*(1-STOP_LOSS): reason="Stop Loss"
                elif price>=entry*(1+TAKE_PROFIT): reason="Take Profit"
                elif price<=pos["highest_price"]*(1-TRAILING_GAP) and pos["highest_price"]>entry*(1+TRAILING_GAP): reason="Trailing Stop"
                else:
                    try:
                        ind=indicators(sym)
                        if ind and (not ind["trend"] or not ind["macd_bull"]): reason="Weak Trend/Momentum"
                    except Exception as e: print("Exit indicator error",sym,e)
                if reason:
                    order=market_sell(sym,float(pos["qty"]))
                    exit_price=avg_fill(order); pnl=(exit_price-entry)*float(pos["qty"])-float(pos.get("entry_fee",0))-exit_price*float(pos["qty"])*FEE_EST
                    state["trades"].append({"symbol":sym,"side":"SELL","price":exit_price,"qty":pos["qty"],"pnl_usdt":pnl,"reason":reason,"time":now(),"orderId":order.get("orderId")})
                    state["events"].append(f"SELL {sym} @ {exit_price:.8f} PNL {pnl:.4f} USDT Reason={reason}")
                    del state["positions"][sym]
                    print(state["events"][-1])
            # Scan entries
            if len(state["positions"])<MAX_POSITIONS:
                for sym in syms:
                    if sym in state["positions"] or len(state["positions"])>=MAX_POSITIONS: continue
                    try:
                        ind=indicators(sym)
                        if not ind or not ind["buy"]: continue
                        bal=balances(); usdt=bal.get("USDT",0)
                        amount=usdt*POSITION_FRACTION
                        if amount<6: break
                        order=market_buy(sym,amount); qty=sum(float(x["qty"]) for x in order.get("fills",[]))
                        if qty<=0:
                            # Query executed quantity when fills are not returned.
                            qty=float(order.get("executedQty",0))
                        entry=avg_fill(order)
                        if qty<=0 or entry<=0: raise RuntimeError("Buy order returned no executed quantity/price")
                        state["positions"][sym]={"qty":qty,"entry_price":entry,"highest_price":entry,"entry_fee":entry*qty*FEE_EST,"entry_time":now(),"orderId":order.get("orderId")}
                        state["trades"].append({"symbol":sym,"side":"BUY","price":entry,"qty":qty,"time":now(),"orderId":order.get("orderId")})
                        state["events"].append(f"BUY {sym} @ {entry:.8f}")
                        print(state["events"][-1])
                    except Exception as e: print("Scan error",sym,str(e)[:220])
            # Dashboard snapshot
            bal=balances(); total_usdt=bal.get("USDT",0)
            open_rows=[]; unreal=0.0
            for sym,pos in state["positions"].items():
                p=float(public_get("/api/v3/ticker/price",{"symbol":sym})["price"])
                up=(p-float(pos["entry_price"]))*float(pos["qty"])-float(pos.get("entry_fee",0))-p*float(pos["qty"])*FEE_EST
                unreal+=up
                open_rows.append({"symbol":sym,"qty":pos["qty"],"buy_price":pos["entry_price"],"current_price":p,
                                  "target_price":pos["entry_price"]*(1+TAKE_PROFIT),"stop_price":pos["entry_price"]*(1-STOP_LOSS),
                                  "unrealized_pnl_usdt":up})
            state["dashboard"]={"mode":"BINANCE SPOT DEMO","quote_balance_usdt":total_usdt,
                "quote_balance_inr":total_usdt*USDT_INR,"unrealized_pnl_usdt":unreal,
                "open_positions":open_rows,"symbols_scanned":len(syms),"updated_at":now()}
            save_state(state)
            print(f"Scanned={len(syms)} Open={len(open_rows)} USDT={total_usdt:.2f} Unrealized={unreal:.4f}")
        except Exception as e:
            state["events"].append("ERROR: "+str(e)[:300]); save_state(state); print("BOT ERROR:",e)
        time.sleep(SCAN_SECONDS)
    # Session end: square off all positions on Demo Spot
    for sym,pos in list(state["positions"].items()):
        try:
            order=market_sell(sym,float(pos["qty"])); px=avg_fill(order); entry=float(pos["entry_price"])
            pnl=(px-entry)*float(pos["qty"])-float(pos.get("entry_fee",0))-px*float(pos["qty"])*FEE_EST
            state["trades"].append({"symbol":sym,"side":"SELL","price":px,"qty":pos["qty"],"pnl_usdt":pnl,"reason":"Session End - Automatic Square Off","time":now(),"orderId":order.get("orderId")})
            del state["positions"][sym]
        except Exception as e: state["events"].append(f"Square-off failed {sym}: {e}")
    state["session_status"]="COMPLETED"; save_state(state)
    print("Session ended. Demo positions squared off where possible.")

if __name__=="__main__": main()
