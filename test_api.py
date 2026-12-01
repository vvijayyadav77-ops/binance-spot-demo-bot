import requests

urls = [
    "https://demo-api.binance.com/api/v3/ping",
    "https://demo-api.binance.com/api/v3/time",
    "https://data-api.binance.vision/api/v3/ping"
]

for url in urls:
    try:
        r = requests.get(url, timeout=15)
        print("\nURL:", url)
        print("STATUS:", r.status_code)
        print("RESPONSE:", r.text[:300])
    except Exception as e:
        print("ERROR:", str(e))