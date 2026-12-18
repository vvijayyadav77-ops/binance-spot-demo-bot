# BINANCE SPOT TRADING CONSTITUTION — V1.0

**Mode:** Paper Trading Only  
**Exchange data:** Binance Spot public market data  
**Direction:** LONG only  
**Starting capital:** ₹10,000  
**Strategy:** Momentum  
**Timeframe:** 5 minutes  
**Coin universe:** Top 100 USDT-quoted Spot symbols by 24-hour quote volume (minimum 1,000,000 USDT)  
**Maximum open positions:** 1  
**Position size:** 90% of available INR cash  
**Fee assumption:** 0.1% per paper buy and sell

## 1. Entry rules
A BUY is permitted only when every condition is true on the latest fully closed 5-minute candle:
- EMA 9 > EMA 21
- EMA 21 is rising versus its previous EMA value
- RSI(14) is between 52 and 70 inclusive
- MACD histogram is positive
- Latest closed-candle volume is greater than the average volume of the previous 20 closed candles
- BTC market filter is not bearish. Bearish means EMA 9 < EMA 21, EMA 21 is not rising, and MACD histogram is negative.
- No position is already open
- Valid Binance INR reference quote is available

## 2. Profit rules
- No partial selling is allowed merely because the position is in profit.
- Trailing activates when the highest observed INR-valued price reaches +0.50% versus entry.
- Trailing stop is 0.50% below the highest observed price.
- The trailing stop can only move upward, never downward.
- If price reaches +3.00% versus entry, sell the entire remaining quantity.
- Whichever full-exit condition triggers first closes the remaining position.

## 3. Loss rules
Thresholds are measured against the original entry price:
- At -0.50%: sell 50% of the then-remaining quantity.
- At -0.75%: sell 50% of the then-remaining quantity.
- At -1.00%: sell all remaining quantity.
- Each threshold is executed once only. If price gaps through multiple levels, the bot processes the deepest applicable rule safely.

## 4. Session rules
- Default session length is 5.7 hours from process start; configurable by `SESSION_HOURS`.
- At session end, the bot stops new entries and attempts to close all remaining paper positions.
- It retries square-off for up to five minutes.
- If live price or valid INR conversion is unavailable, it must not invent a conversion or falsely claim that the position was closed. It reports square-off failure and retains the open paper position in state.

## 5. INR display and conversion
- Coin prices originate from Binance Spot USDT-quoted markets.
- USDT/INR is fetched from Binance's public Fiat reference quote endpoint for India, with separate BUY and SELL indicative quotes when available.
- This is **not** a Binance Spot USDTINR order-book pair and is not guaranteed to equal a P2P ad, bank rate, or executable spot rate.
- No hardcoded ₹90/₹100/etc. fallback is permitted.
- If the reference quote is missing, INR valuation is unavailable and new BUYs are blocked.
- Dashboard must display the conversion source, quote type, and timestamp to avoid presenting an indicative quote as an exact spot execution price.

## 6. Absolute restrictions
- No live Binance orders, API trading keys, margin, futures, shorts, or leverage.
- No BUY without every entry condition.
- No guessed INR conversion.
- No unauthorized strategy changes.
- All paper fills use the observed ticker price and configured fee assumption; they do not model order-book slippage.

## 7. Version policy
Only the owner may approve changes. Record each approved change by incrementing the constitution version.
