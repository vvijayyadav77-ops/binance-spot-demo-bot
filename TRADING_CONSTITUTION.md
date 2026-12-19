# BINANCE SPOT TRADING CONSTITUTION — V1.1

**Mode:** Paper trading only — real orders permanently disabled  
**Market data:** Binance Spot public endpoints  
**Direction:** LONG only  
**Starting capital:** ₹10,000  
**Position allocation:** 90% of available cash, including the 0.1% entry fee within that allocation  
**Maximum open positions:** 1  
**Strategy:** Momentum only  
**Timeframe:** 5-minute closed candles  
**Universe:** Up to 100 liquid USDT-quoted Binance Spot pairs with at least 1,000,000 USDT 24-hour quote volume  
**Fee assumption:** 0.1% per paper buy and sell

## 1. Entry constitution

A BUY is permitted only when every condition passes on the latest fully closed 5-minute candle:

1. EMA 9 > EMA 21.
2. EMA 21 is rising versus its previous value.
3. RSI(14) is between 52 and 70 inclusive.
4. MACD histogram is positive.
5. Latest closed-candle volume is greater than the average volume of the previous 20 closed candles.
6. BTC protection filter is not bearish. BTC is bearish when EMA 9 < EMA 21, EMA 21 is flat/falling, and MACD histogram is negative.
7. No open position exists.
8. A fresh Binance P2P INR BUY reference is available.

All five coin momentum checks are mandatory; the score ranks only candidates that already passed every check. The bot selects the highest momentum score, using 24-hour quote volume only as a tie-breaker. It does not buy simply because a coin has the largest turnover.

## 2. Position and fees

- One LONG position maximum.
- Allocate 90% of available cash.
- Paper entry and exit fee assumption is 0.1% each side.
- No live order endpoint, trading key, margin, futures, leverage, or short position is permitted.

## 3. Profit protection

- No partial selling merely because a position is profitable.
- Trailing activates after the highest observed price reaches +0.50% from entry.
- Initial trailing distance is 0.50% below the highest observed price.
- The trailing stop can only rise; it never moves down.
- At +3.00% from entry, close the entire remaining position.
- The first full-exit condition reached closes the remaining position.

## 4. Loss protection

Measured from the original entry price:
- At -0.50%, sell 50% of the then-remaining quantity.
- At -0.75%, sell 50% of the then-remaining quantity.
- At -1.00%, close all remaining quantity.
- Each staged threshold executes once. If price gaps through multiple thresholds, process the applicable stages and final exit in the same management cycle.

## 5. Live INR conversion

- Fetch both sides from Binance P2P public advertisements without an API key.
- Our BUY quote uses Binance P2P `tradeType=SELL` (advertisers selling USDT).
- Our SELL quote uses Binance P2P `tradeType=BUY` (advertisers buying USDT).
- Use a ₹1,000 reference amount, filter ads whose advertised limits cannot accommodate it, and calculate the median of up to the five best-priced eligible ads.
- Refresh the cache every 45 seconds.
- Display BUY, SELL, midpoint, source, update time, and ad counts separately.
- This is an indicative P2P advertisement reference, not a Binance Spot USDT/INR order book or guaranteed executable fill.
- If the P2P quote is unavailable, display unavailable and block new BUYs. Never substitute a hardcoded rate or daily FX reference.

## 6. Dashboard and publishing

- Dashboard JSON snapshot refresh: 10 seconds.
- Browser independently requests live Binance Spot ticker prices every 3 seconds for displayed watchlist symbols and open positions.
- Open P&L and equity are recalculated from latest live ticker prices; if INR conversion is unavailable, INR valuation is shown as unavailable rather than fabricated.
- GitHub Actions publishes updated paper state to the repository.

## 7. Session end

- Default session duration is 5.7 hours.
- Stop new entries at session end and attempt to close the open paper position.
- Retry square-off for up to five minutes.
- If a valid price or INR SELL quote is unavailable, do not fake a close; retain the position and report square-off failure.

## 8. Version control

Only owner-approved changes are allowed. This revision aligns the bot, dashboard, and machine-readable rules under Constitution V1.1.
