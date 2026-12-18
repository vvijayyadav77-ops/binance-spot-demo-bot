const DATA_URL = "data/trading_data.json";
const INR = new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",maximumFractionDigits:2});
const NUM = (v,d=4)=>Number.isFinite(Number(v))?Number(v).toLocaleString("en-IN",{maximumFractionDigits:d}):"—";
const pct = v=>Number.isFinite(Number(v))?`${Number(v).toFixed(2)}%`:"—";
const set=(id,value)=>{const e=document.getElementById(id);if(e)e.textContent=value??"—";};
function time(v){if(!v)return"—";try{return new Date(v).toLocaleString("en-IN",{timeZone:"Asia/Kolkata"});}catch{return v;}}
function quality(s){return s.eligible?'<span class="good">BUY PASS</span>':'<span class="warn">NO BUY</span>';}
function renderPosition(positions,market){
 const box=document.getElementById("position");
 if(!positions?.length){box.innerHTML='<p class="empty">No open position</p>';return;}
 const p=positions[0],rate=market?.usdt_inr?.mid,live=market?.live_prices_usdt?.[p.symbol];
 const liveInr=live&&rate?live*rate:null;
 const gain=liveInr&&p.entry_price_inr?(liveInr/p.entry_price_inr-1)*100:null;
 box.innerHTML=`<div class="grid info">
 <div><label>Symbol</label><b>${p.symbol}</b></div>
 <div><label>Quantity Remaining</label><b>${NUM(p.quantity,8)}</b></div>
 <div><label>Entry Price (INR reference)</label><b>${p.entry_price_inr?INR.format(p.entry_price_inr):"—"}</b></div>
 <div><label>Current Price (INR reference)</label><b>${liveInr?INR.format(liveInr):"—"}</b></div>
 <div><label>Unrealised Move</label><b class="${gain>=0?'good':'bad'}">${pct(gain)}</b></div>
 <div><label>Highest Price</label><b>${p.highest_price_inr?INR.format(p.highest_price_inr):"—"}</b></div>
 <div><label>Trailing Stop</label><b>${p.trailing_stop_inr?INR.format(p.trailing_stop_inr):"Not active"}</b></div>
 <div><label>Trailing Status</label><b>${p.trailing_active?"ACTIVE":"WAITING +0.50%"}</b></div></div>`;
}
function renderWatch(rows){
 const body=document.getElementById("watchRows");
 if(!rows?.length){body.innerHTML='<tr><td colspan="9">No market data available</td></tr>';return;}
 body.innerHTML=rows.map(s=>{
  const c=s.checks||{};
  const emaPass=c.ema9_above_ema21&&c.ema21_rising;
  const macd=c.macd_histogram_positive;
  const vol=c.volume_confirmation;
  return `<tr><td>${s.symbol}</td><td>${NUM(s.price_quote,8)}</td>
  <td>${s.price_inr_reference?INR.format(s.price_inr_reference):"Unavailable"}</td>
  <td>${pct(s.change_24h_pct)}</td><td>${NUM(s.rsi,2)}</td>
  <td class="${emaPass?'good':'bad'}">${emaPass?'PASS':'FAIL'}</td>
  <td class="${macd?'good':'bad'}">${macd?'PASS':'FAIL'}</td>
  <td class="${vol?'good':'bad'}">${vol?'PASS':'FAIL'}</td><td>${quality(s)}</td></tr>`;
 }).join("");
}
function renderTrades(rows){
 const body=document.getElementById("tradeRows");
 if(!rows?.length){body.innerHTML='<tr><td colspan="9">No trades yet</td></tr>';return;}
 body.innerHTML=[...rows].reverse().slice(0,30).map(t=>`<tr>
 <td>${time(t.time)}</td><td class="${t.side==='BUY'?'good':'bad'}">${t.side}</td><td>${t.symbol}</td>
 <td>${NUM(t.quantity,8)}</td><td>${NUM(t.price_quote,8)}</td>
 <td>${t.price_inr_reference?INR.format(t.price_inr_reference):"—"}</td>
 <td>${INR.format(Number(t.fee_inr||0))}</td>
 <td class="${Number(t.realised_pnl_inr)>=0?'good':'bad'}">${INR.format(Number(t.realised_pnl_inr||0))}</td>
 <td>${t.reason||"—"}</td></tr>`).join("");
}
async function refresh(){
 try{
  const res=await fetch(`${DATA_URL}?t=${Date.now()}`,{cache:"no-store"});
  if(!res.ok)throw new Error(`HTTP ${res.status}`);
  const d=await res.json(),m=d.market||{},e=m.equity||{},fx=m.usdt_inr||{};
  set("botStatus",d.bot_status||"UNKNOWN");
  set("initial",INR.format(Number(d.initial_balance_inr||0)));
  set("cash",INR.format(Number(e.cash_inr??d.cash_inr??0)));
  set("equity",INR.format(Number(e.equity_inr??0)));
  set("realised",INR.format(Number(e.realised_pnl_inr??d.realised_pnl_inr??0)));
  set("unrealised",INR.format(Number(e.unrealised_pnl_inr??0)));
  set("fees",INR.format(Number(e.total_fees_inr??d.total_fees_inr??0)));
  set("btc",m.btc_market||"—");
  set("rate",fx.mid?`₹${NUM(fx.mid,6)} / USDT`:"Unavailable");
  set("buyRate",fx.buy?`₹${NUM(fx.buy,6)}`:"Unavailable");
  set("sellRate",fx.sell?`₹${NUM(fx.sell,6)}`:"Unavailable");
  set("rateSource",fx.source||m.inr_conversion_status||"—");
  set("rateTime",time(fx.updated_at));
  set("scanCount",m.scan_count??"—");set("buySignals",m.buy_signal_count??"—");
  set("sessionStart",time(d.session?.start_ist));set("sessionEnd",time(d.session?.end_ist));
  set("sessionStatus",d.session?.status||"—");set("lastUpdate",time(d.last_update));
  renderPosition(d.positions,m);renderWatch(d.watchlist||[]);renderTrades(d.trades||[]);
 }catch(err){set("botStatus","DATA FILE UNAVAILABLE");console.error(err);}
}
refresh();setInterval(refresh,10000);
