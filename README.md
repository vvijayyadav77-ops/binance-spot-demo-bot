# Binance Spot Constitution Paper Bot

A LONG-only, Momentum-based **paper trading** project. It reads public Binance Spot market data and never sends live orders.

## Files
- `bot.py` — complete paper trading engine
- `RULES.json` — machine-readable rule configuration/reference
- `TRADING_CONSTITUTION.md` — human-readable master rulebook
- `index.html`, `style.css`, `script.js` — dashboard
- `.github/workflows/paper-bot.yml` — scheduled GitHub Actions session
- `data/trading_data.json` — persistent paper ledger and dashboard data

## Constitution summary
- Initial capital: ₹10,000
- 5-minute closed candles; top 100 USDT Spot markets (minimum 24h quote volume 1,000,000 USDT)
- One LONG position maximum; 90% of available cash
- BUY: EMA9 > EMA21, rising EMA21, RSI 52–70, positive MACD histogram, volume above previous 20 closed-candle average, BTC not bearish
- Profit: no partial profit selling; trailing activates at +0.50%, trails 0.50% below highest INR reference value; +3.00% full exit
- Loss: -0.50% sells half; -0.75% sells half of remaining; -1.00% sells all remaining
- Session default: 5.7 hours; stop new entries and attempt to square off all remaining positions at session end

## INR conversion — important accuracy limitation
The bot requests Binance's public Fiat reference quote for USDT/INR in India and records BUY and SELL quotes separately. This is an **indicative fiat reference quote**, not a Binance Spot USDTINR order-book pair. It may differ from P2P ads, bank conversion rates, or an executable conversion. The dashboard labels this clearly and shows the quote timestamp. No hardcoded exchange rate is used. If the quote is unavailable, new BUYs are blocked; session square-off retries and does not invent a conversion.

For direct chart matching, compare the native Binance Spot pair price in USDT first. INR is a derived reference value: `coin USDT price × Binance Fiat USDT/INR reference`.

## GitHub setup
1. Upload all files/folders to the repository root, preserving `.github/workflows/paper-bot.yml`.
2. In GitHub repository settings, open **Settings → Actions → General → Workflow permissions** and allow read/write access.
3. Enable GitHub Pages: **Settings → Pages → Deploy from a branch → main → /(root)**.
4. Open **Actions** and run “Binance Constitution Paper Bot” manually once, or wait for the schedule.
5. Dashboard reads `data/trading_data.json`; GitHub Pages reflects the most recently committed snapshot.

## Session timing
Default `SESSION_HOURS=5.7` (5 hours 42 minutes) from the start of each workflow run. Scheduled workflows are six hours apart. GitHub Actions scheduling is not a real-time exchange server and may start late; there can be a gap between sessions. At session end the bot stops entries and retries paper square-off for up to five minutes.

## Safety / model limitations
- Paper fills use the observed ticker price and 0.1% fee; no order-book slippage is simulated.
- Public ticker and candle data can be delayed or temporarily unavailable.
- GitHub Actions and GitHub Pages are not guaranteed second-by-second live feeds. Dashboard refreshes every 10 seconds, while the bot commits snapshots periodically.
- If session-end price or INR conversion is unavailable for the retry window, the bot flags square-off failure instead of falsely claiming that the position closed.
- Do not add live trading credentials; this project has no live order endpoint or trading-key requirement.
