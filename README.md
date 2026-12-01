# Binance Spot Demo Bot

**Demo-only starter project.** The order endpoint is hard-coded to `https://demo-api.binance.com`. Do not replace it with a live endpoint.

## GitHub setup
1. Upload all files/folders from this ZIP to the root of your new repository.
2. In Settings → Secrets and variables → Actions, add:
   - `BINANCE_API_KEY`
   - `BINANCE_API_SECRET`
3. In Settings → Pages, deploy from `main` / root if you want the dashboard page.
4. Actions → Binance Spot Demo Bot → Run workflow.

## Important
- Uses Binance Spot Demo REST API and public market-data API.
- Strategy: EMA9 > EMA21, EMA21 rising, RSI 52–70, bullish MACD, and volume above prior 20-candle average.
- Maximum 3 positions; market buy/sell; 1.5% stop, 3% take profit, 1.2% trailing stop; weak trend/momentum exit.
- Session is about 5.8 hours so the workflow has time to square off positions before the 6-hour Actions limit.
- `POSITION_FRACTION=0.30` means up to 30% of available USDT per entry, not 95%.
- This code has not been run against your private Demo account. First run is a connectivity and controlled demo validation, not a guarantee of profit.
- Check API permissions in Binance. Enable reading and Spot trading only if possible; keep withdrawals disabled. Never share keys.
- Binance Demo API reference: https://developers.binance.info/en/docs/products/spot/demo-mode/general-info
