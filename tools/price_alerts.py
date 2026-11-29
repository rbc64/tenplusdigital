"""Profit Projector price alerts -> Telegram.

Runs on GitHub Actions every few minutes (see .github/workflows/price-alerts.yml),
so it works when none of your devices are on.

Alert list: projector-alerts/alerts.json, e.g.
  {"alerts": [
     {"coin": "ETH", "above": 3250, "note": "+2.25% target"},
     {"coin": "ETH", "below": 2900, "note": "DCA -5%"}
  ]}
Each alert sends one Telegram message, then gets "fired" set so it won't repeat.
Needs repository secrets TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID.
"""
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone

PATH = "projector-alerts/alerts.json"
GECKO = {"BTC": "bitcoin", "ETH": "ethereum", "BNB": "binancecoin", "SOL": "solana", "XRP": "ripple",
         "DOGE": "dogecoin", "ADA": "cardano", "AVAX": "avalanche-2", "LINK": "chainlink",
         "LTC": "litecoin", "TRX": "tron", "DOT": "polkadot"}


def get_json(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": "profit-projector-alerts"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def prices(coins):
    """Binance first; Binance.US and CoinGecko as fallbacks (GitHub's servers are in the US)."""
    syms = json.dumps([c + "USDT" for c in coins], separators=(",", ":"))
    for host in ("https://data-api.binance.vision", "https://api.binance.com", "https://api.binance.us"):
        try:
            data = get_json(f"{host}/api/v3/ticker/price?symbols={urllib.parse.quote(syms)}")
            out = {d["symbol"][:-4]: float(d["price"]) for d in data}
            if out:
                return out, host
        except Exception as e:  # blocked region, unknown symbol, timeout...
            print(f"{host}: {e}")
    ids = ",".join(GECKO[c] for c in coins if c in GECKO)
    data = get_json(f"https://api.coingecko.com/api/v3/simple/price?ids={ids}&vs_currencies=usd")
    back = {v: k for k, v in GECKO.items()}
    return {back[k]: float(v["usd"]) for k, v in data.items()}, "coingecko"


def send(text):
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        print("Telegram secrets are not set; skipping message:", text)
        return False
    body = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
    with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", body, timeout=15) as r:
        return json.load(r).get("ok", False)


def fmt(p):
    return f"{p:,.2f}" if p >= 100 else f"{p:,.4f}" if p >= 1 else f"{p:.6f}"


def main():
    if os.environ.get("SEND_TEST") == "true":
        try:
            live, source = prices(["ETH"])
            extra = f"\nETH is {fmt(live['ETH'])} right now (prices from {source.replace('https://', '')})."
        except Exception as e:
            extra = f"\nCouldn't read prices: {e}"
        print(extra)
        ok = send("Profit Projector: test message. Telegram alerts are working." + extra)
        print("Test sent" if ok else "Test failed")
        return 0 if ok else 1
    with open(PATH) as f:
        doc = json.load(f)
    alerts = doc.get("alerts", [])
    waiting = [a for a in alerts if not a.get("fired") and a.get("coin")]
    if not waiting:
        print("No active alerts.")
        return 0
    coins = sorted({a["coin"].upper() for a in waiting})
    live, source = prices(coins)
    print(f"Prices from {source}: {live}")
    changed = False
    for a in waiting:
        coin, now = a["coin"].upper(), live.get(a["coin"].upper())
        if now is None:
            continue
        if "above" in a and now >= float(a["above"]):
            word, level = "above", float(a["above"])
        elif "below" in a and now <= float(a["below"]):
            word, level = "below", float(a["below"])
        else:
            continue
        note = f"\n{a['note']}" if a.get("note") else ""
        text = f"{coin} is {word} {fmt(level)}  (now {fmt(now)}){note}\nhttps://tenplusdigital.com/projector/"
        if send(text):
            a["fired"] = datetime.now(timezone.utc).isoformat(timespec="minutes")
            changed = True
            print("Sent:", text.replace("\n", " | "))
    if changed:
        with open(PATH, "w") as f:
            json.dump(doc, f, indent=2)
            f.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
