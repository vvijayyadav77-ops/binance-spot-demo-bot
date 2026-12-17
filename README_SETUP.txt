BINANCE PAPER BOT UPDATE - INSTALLATION

IMPORTANT
- This is PAPER TRADING only. It never sends real Binance orders.
- Make a backup of your existing data/trading_data.json before replacing files.
- This package keeps the supplied Momentum-only LONG strategy, ₹10,000 starting-capital default, one position, SL 1.5%, TP 4.5%, BTC filter and profit shield.
- Existing account data is preserved by bot.py if the JSON has the expected keys. Do not delete trading_data.json unless you intentionally want a fresh account.

1) COPY FILES
Copy bot.py, index.html, style.css, script.js and worker.js into your repository.
Copy .github/workflows/trading.yml into the same path in your repository.
Keep your existing data/trading_data.json.

2) CREATE CLOUDFLARE WORKER + KV
- Create a Cloudflare KV namespace, e.g. BOT_CONTROL.
- Create a Worker and paste worker.js.
- Bind the KV namespace to the Worker using binding name CONTROL_KV.
- Add Worker environment variables/secrets:
  CONTROL_TOKEN = a long random secret (at least 32 random characters)
  DASHBOARD_PIN = a strong private PIN/passphrase
  ALLOWED_ORIGIN = exact GitHub Pages origin, e.g. https://YOUR-USERNAME.github.io
- Deploy the Worker and copy its HTTPS URL.

3) GITHUB ACTIONS SECRETS
Repository -> Settings -> Secrets and variables -> Actions -> New repository secret:
  CONTROL_URL   = deployed Worker URL, e.g. https://your-worker.your-subdomain.workers.dev
  CONTROL_TOKEN = exactly the same value as Worker CONTROL_TOKEN

4) DASHBOARD WORKER URL
In script.js replace:
  PASTE_YOUR_CLOUDFLARE_WORKER_URL_HERE
with your deployed Worker URL. Do not put CONTROL_TOKEN in script.js.

5) START
- Commit/push all files.
- GitHub -> Actions -> Binance Paper Trading Bot -> Run workflow.
- Open the GitHub Pages dashboard.
- Click Force Square Off and enter the Dashboard PIN.
- Force Square Off closes the current paper position and does NOT pause entries.
- Pause New Entries blocks new entries but still manages an existing position.
- Resume New Entries allows new entries again.

LIVE DATA LIMITATION
The browser checks the GitHub Pages JSON every 1 second, but this workflow publishes JSON to GitHub every 60 seconds. Therefore the displayed account data can be up to about 60 seconds behind the running bot. The 1-second polling alone cannot make GitHub Pages data truly one-second live. Do not reduce the Git commit interval to 1 second; it would create excessive commits and can hit GitHub limits.

COMMAND BEHAVIOUR
- The bot polls the Worker for commands about once per second.
- A command is queued for up to 5 minutes and removed only after the bot acknowledges successful processing.
- Run only one bot workflow instance at a time. The Worker command queue is designed for one running bot process.
- If the bot is offline, a command can remain queued until it expires.
- Force square-off is a simulated close at the latest public ticker price fetched when the bot processes the command; it is not a guaranteed exchange fill.
