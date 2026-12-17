// Replace this with your deployed Cloudflare Worker URL, e.g. https://your-worker.your-subdomain.workers.dev
const CONTROL_API_URL = "PASTE_YOUR_CLOUDFLARE_WORKER_URL_HERE";
const DATA_URL = "./data/trading_data.json";
const REFRESH_INTERVAL = 1000;

function el(id){return document.getElementById(id)}
function num(v){return Number(v || 0)}
function money(v){return "₹"+num(v).toLocaleString("en-IN",{minimumFractionDigits:2,maximumFractionDigits:2})}
function fixed(v){return num(v).toFixed(2)}
function escapeHTML(v){return String(v ?? "").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#039;"}[c]))}
function formatTime(v){if(!v)return "--";const d=new Date(v);return isNaN(d.getTime())?String(v):d.toLocaleString("en-IN")}
function setText(id,value){const node=el(id);if(node)node.textContent=value}
function setPNL(id,value){const node=el(id);if(!node)return;const n=num(value);node.textContent=money(n);node.classList.toggle("positive",n>=0);node.classList.toggle("negative",n<0)}
function duration(seconds){const s=Math.max(0,Math.floor(num(seconds)));const m=Math.floor(s/60);const r=s%60;return `${String(m).padStart(2,"0")}:${String(r).padStart(2,"0")} / 30:00`}

function updateStatus(d){
  const status=d.bot_status||"UNKNOWN";setText("botStatus",status);
  const dot=el("statusDot");if(dot)dot.className="dot "+(status==="RUNNING"?"online":"offline");
  setText("sessionStatus",d.session_status||"RUNNING");
  setText("botError",d.error||"None");
}
function updateAccount(d){
  const a=d.account||{},c=d.config||{};
  setText("startingCapital",money(c.initial_balance_inr||10000));
  setText("equity",money(a.equity_inr));setText("cash",money(a.cash_inr));
  setPNL("totalPnl",a.total_pnl_inr);setPNL("realisedPnl",a.realised_pnl_inr);
  setPNL("unrealisedPnl",a.unrealised_pnl_inr);setText("fees",money(a.total_fees_inr));
}
function updateRules(d){
  const c=d.config||{},m=d.market||{},paused=Boolean((d.control||{}).entries_paused);
  setText("maxPositions",c.max_open_positions??1);
  setText("btcTrend",m.btc_trend||d.btc_trend||"DATA UNAVAILABLE");
  const btc=el("btcTrend");if(btc){btc.classList.toggle("negative",btc.textContent==="BEARISH");btc.classList.toggle("positive",btc.textContent==="BULLISH")}
  const sh=el("shieldStatus");if(sh){sh.textContent=c.profit_shield?"ACTIVE":"INACTIVE";sh.className="badge "+(c.profit_shield?"green":"red")}
  const es=el("entryStatus");if(es){es.textContent=paused?"PAUSED":"ENABLED";es.className="badge "+(paused?"red":"green")}
}
function updatePositions(d){
  const list=d.positions||[];setText("positionCount",`${list.length} / 1`);
  const body=el("positionsBody");if(!body)return;
  if(!list.length){body.innerHTML='<tr><td colspan="10">No Open Position</td></tr>';return}
  body.innerHTML=list.slice(0,1).map(p=>{
    const pnl=num(p.unrealised_pnl_inr),loss=num(p.loss_duration_seconds);
    return `<tr><td><strong>${escapeHTML(p.symbol)}</strong></td><td>${escapeHTML(p.strategy||"MOMENTUM")}</td>
      <td>${money(p.entry_price_inr)}</td><td>${money(p.current_price_inr)}</td>
      <td>${money(p.target_price_inr)}</td><td>${money(p.stop_loss_price_inr)}</td>
      <td>${num(p.trailing_stop_inr)>0?money(p.trailing_stop_inr):"--"}</td>
      <td>${num(p.locked_profit_pct)>0?fixed(p.locked_profit_pct)+"%":"Not locked"}</td>
      <td class="${pnl>=0?"positive":"negative"}">${money(pnl)}</td>
      <td class="${loss>0?"negative":"positive"}">${loss>0?duration(loss):"00:00 / 30:00"}</td></tr>`;
  }).join("");
}
function updateStrategy(d){
  const s=(d.strategy_stats||{}).momentum||{};
  setText("momentumTrades",s.trades||0);setPNL("momentumPnl",s.realised_pnl_inr);
}
function updateWatchlist(d){
  const coins=d.market_watchlist||d.watchlist||[];
  const bullish=coins.filter(x=>String(x.trend||"").toUpperCase().includes("BULL")).slice(0,5);
  const bearish=coins.filter(x=>String(x.trend||"").toUpperCase().includes("BEAR")).slice(0,5);
  const render=(arr,bodyId,label,cls)=>{
    const body=el(bodyId);if(!body)return;
    body.innerHTML=arr.length?arr.map(x=>`<tr><td><strong>${escapeHTML(x.symbol)}</strong></td><td>${money(x.price_inr||x.price)}</td><td class="${cls}">${label}</td></tr>`).join(""):`<tr><td colspan="3">No ${label} Coins</td></tr>`;
  };
  render(bullish,"bullishCoinsBody","BULLISH","positive");
  render(bearish,"bearishCoinsBody","BEARISH","negative");
}
function updateTrades(d){
  const body=el("tradesBody");if(!body)return;
  const trades=[...(d.trades||[])].reverse().slice(0,30);
  body.innerHTML=trades.length?trades.map(t=>{
    const pnl=num(t.net_pnl_inr);
    return `<tr><td>${formatTime(t.time)}</td><td><strong>${escapeHTML(t.symbol)}</strong></td>
      <td>${escapeHTML(t.strategy||"MOMENTUM")}</td><td>${escapeHTML(t.side||"LONG")}</td>
      <td>${money(t.entry_price_inr)}</td><td>${money(t.exit_price_inr)}</td>
      <td class="${pnl>=0?"positive":"negative"}">${money(pnl)}</td><td>${escapeHTML(t.reason)}</td></tr>`;
  }).join(""):'<tr><td colspan="8">No Trades Yet</td></tr>';
}
function updateInfo(d){
  setText("lastUpdate",formatTime(d.updated_at));setText("lastScan",formatTime(d.last_scan));
  const t=d.updated_at?new Date(d.updated_at).getTime():0;
  const age=t?Math.max(0,Math.floor((Date.now()-t)/1000)):null;
  setText("marketFreshness",age===null?"No data":age<=10?`JSON updated ${age}s ago`:`STALE: ${age}s old`);
  const a=(d.control||{}).last_manual_action;
  setText("lastAction",a?`${a.command} · ${formatTime(a.time)}`:"--");
}
function renderDashboard(d){
  updateStatus(d);updateAccount(d);updateRules(d);updatePositions(d);
  updateStrategy(d);updateWatchlist(d);updateTrades(d);updateInfo(d);
}
async function loadDashboard(){
  try{
    const response=await fetch(DATA_URL+"?t="+Date.now(),{cache:"no-store"});
    if(!response.ok)throw new Error("HTTP "+response.status);
    const data=await response.json();renderDashboard(data);
  }catch(err){
    console.error("Dashboard fetch error:",err);
    setText("botStatus","DATA CONNECTION ERROR");
    const dot=el("statusDot");if(dot)dot.className="dot offline";
    setText("marketFreshness","Connection error");
  }
}
let commandBusy=false;
async function sendCommand(command){
  if(commandBusy)return;
  if(!CONTROL_API_URL.startsWith("https://") || CONTROL_API_URL.includes("PASTE_YOUR")){
    setText("commandStatus","Set CONTROL_API_URL in script.js after deploying the Worker.");
    return;
  }
  let message="";
  if(command==="square_off"){
    message="Force Square Off will close the current open paper position. Trading will remain enabled. Continue?";
  }else if(command==="pause"){
    message="Pause new entries? Existing open position will still be managed by Stop Loss and Profit Shield.";
  }else{
    message="Resume new entries?";
  }
  if(!window.confirm(message))return;
  const pin=window.prompt("Enter your Dashboard PIN:");
  if(pin===null || !pin.trim())return;
  commandBusy=true;
  ["squareOffBtn","pauseBtn","resumeBtn"].forEach(id=>{if(el(id))el(id).disabled=true});
  setText("commandStatus","Sending command securely...");
  try{
    const response=await fetch(CONTROL_API_URL.replace(/\/$/,"")+"/command",{
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({command,pin:pin.trim(),request_id:crypto.randomUUID()})
    });
    const result=await response.json();
    if(!response.ok)throw new Error(result.error||`HTTP ${response.status}`);
    setText("commandStatus",`Command queued: ${command}. Bot will process it on its next poll.`);
  }catch(err){
    setText("commandStatus","Command failed: "+err.message);
  }finally{
    commandBusy=false;
    ["squareOffBtn","pauseBtn","resumeBtn"].forEach(id=>{if(el(id))el(id).disabled=false});
  }
}
el("squareOffBtn")?.addEventListener("click",()=>sendCommand("square_off"));
el("pauseBtn")?.addEventListener("click",()=>sendCommand("pause"));
el("resumeBtn")?.addEventListener("click",()=>sendCommand("resume"));

loadDashboard();
setInterval(loadDashboard,REFRESH_INTERVAL);
