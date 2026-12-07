"""
Quotex UP / DOWN Signal Tool
----------------------------
A small Python website (NO extra installs needed - only Python itself).

What it does:
  - Takes REAL market data (free Yahoo Finance candles, no API key)
  - Runs 6 well-known indicators on the last closed candle
  - Each indicator votes UP or DOWN for the NEXT candle
  - Shows one final signal + confidence + the reason for every vote
  - Backtests the same logic on past candles and shows its real win rate

Honest note:
  No tool can predict the market for sure. On Quotex, "OTC" pairs are
  priced by Quotex itself, so outside data cannot match them exactly.
  Use this on REAL pairs (EUR/USD, GBP/USD, BTC/USD...), on a demo
  account first, and never risk money you cannot lose.

Run:
  python app.py
  then open http://localhost:8000 in your browser
"""

import json
import math
import urllib.request
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import gemini

PORT = 8000

# Quotex-style asset name  ->  Yahoo Finance symbol
ASSETS = {
    "EUR/USD": "EURUSD=X",
    "GBP/USD": "GBPUSD=X",
    "USD/JPY": "USDJPY=X",
    "AUD/USD": "AUDUSD=X",
    "USD/CAD": "USDCAD=X",
    "EUR/GBP": "EURGBP=X",
    "GBP/JPY": "GBPJPY=X",
    "EUR/JPY": "EURJPY=X",
    "BTC/USD": "BTC-USD",
    "ETH/USD": "ETH-USD",
    "Gold (XAU/USD)": "GC=F",
    "Silver (XAG/USD)": "SI=F",
}

TIMEFRAMES = {  # label -> (yahoo interval, range to download)
    "1 minute":  ("1m",  "1d"),
    "5 minutes": ("5m",  "5d"),
    "15 minutes": ("15m", "1mo"),
}


# ---------------------------------------------------------------- data
def fetch_candles(symbol, interval, rng):
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/"
           + urllib.parse.quote(symbol, safe="")
           + f"?interval={interval}&range={rng}")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.loads(r.read().decode())
    result = data["chart"]["result"][0]
    ts = result["timestamp"]
    q = result["indicators"]["quote"][0]
    candles = []
    for i, t in enumerate(ts):
        o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
        if None in (o, h, l, c):
            continue
        candles.append({"t": t, "o": o, "h": h, "l": l, "c": c})
    return candles


# ---------------------------------------------------------------- indicators
def ema(values, period):
    if len(values) < period:
        return None
    k = 2 / (period + 1)
    e = sum(values[:period]) / period
    for v in values[period:]:
        e = v * k + e * (1 - k)
    return e


def rsi(closes, period=14):
    if len(closes) <= period:
        return None
    gains, losses = 0.0, 0.0
    for i in range(-period, 0):
        d = closes[i] - closes[i - 1]
        gains += max(d, 0)
        losses += max(-d, 0)
    if losses == 0:
        return 100.0
    rs = (gains / period) / (losses / period)
    return 100 - 100 / (1 + rs)


def macd_hist(closes):
    if len(closes) < 35:
        return None
    def ema_series(values, period):
        k = 2 / (period + 1)
        out = [sum(values[:period]) / period]
        for v in values[period:]:
            out.append(v * k + out[-1] * (1 - k))
        return out
    fast = ema_series(closes, 12)
    slow = ema_series(closes, 26)
    macd_line = [f - s for f, s in zip(fast[-len(slow):], slow)]
    if len(macd_line) < 9:
        return None
    signal = ema_series(macd_line, 9)
    return macd_line[-1] - signal[-1]


def stochastic(candles, period=14):
    if len(candles) < period:
        return None
    win = candles[-period:]
    hi = max(c["h"] for c in win)
    lo = min(c["l"] for c in win)
    if hi == lo:
        return 50.0
    return 100 * (candles[-1]["c"] - lo) / (hi - lo)


def bollinger_pos(closes, period=20):
    """Where is price inside the Bollinger Band? 0=bottom, 100=top."""
    if len(closes) < period:
        return None
    win = closes[-period:]
    mid = sum(win) / period
    sd = math.sqrt(sum((x - mid) ** 2 for x in win) / period)
    upper, lower = mid + 2 * sd, mid - 2 * sd
    if upper == lower:
        return 50.0
    return 100 * (closes[-1] - lower) / (upper - lower)


# ---------------------------------------------------------------- signal logic
def get_signal(candles):
    """Returns (direction, confidence 50-100, [ (name, vote, reason), ... ])"""
    closes = [c["c"] for c in candles]
    votes = []  # (name, +weight for UP / -weight for DOWN, reason)

    # 1) Trend: EMA 9 vs EMA 21
    e9, e21 = ema(closes, 9), ema(closes, 21)
    if e9 is not None and e21 is not None:
        if e9 > e21:
            votes.append(("Trend (EMA 9/21)", 2, "Fast EMA is above slow EMA - uptrend"))
        else:
            votes.append(("Trend (EMA 9/21)", -2, "Fast EMA is below slow EMA - downtrend"))

    # 2) RSI 14
    r = rsi(closes)
    if r is not None:
        if r < 30:
            votes.append(("RSI (14)", 2, f"RSI is {r:.0f} - oversold, price likely to bounce UP"))
        elif r > 70:
            votes.append(("RSI (14)", -2, f"RSI is {r:.0f} - overbought, price likely to fall DOWN"))
        elif r >= 55:
            votes.append(("RSI (14)", 1, f"RSI is {r:.0f} - buyers are stronger"))
        elif r <= 45:
            votes.append(("RSI (14)", -1, f"RSI is {r:.0f} - sellers are stronger"))
        else:
            votes.append(("RSI (14)", 0, f"RSI is {r:.0f} - neutral zone, no vote"))

    # 3) MACD histogram
    h = macd_hist(closes)
    if h is not None:
        if h > 0:
            votes.append(("MACD", 2, "MACD histogram is positive - momentum is UP"))
        else:
            votes.append(("MACD", -2, "MACD histogram is negative - momentum is DOWN"))

    # 4) Stochastic
    s = stochastic(candles)
    if s is not None:
        if s < 20:
            votes.append(("Stochastic", 1, f"Stochastic is {s:.0f} - oversold, bounce UP likely"))
        elif s > 80:
            votes.append(("Stochastic", -1, f"Stochastic is {s:.0f} - overbought, fall DOWN likely"))
        elif s >= 50:
            votes.append(("Stochastic", 1, f"Stochastic is {s:.0f} - upper half, buyers in control"))
        else:
            votes.append(("Stochastic", -1, f"Stochastic is {s:.0f} - lower half, sellers in control"))

    # 5) Bollinger Band position
    b = bollinger_pos(closes)
    if b is not None:
        if b <= 5:
            votes.append(("Bollinger Bands", 1, "Price is touching the lower band - bounce UP likely"))
        elif b >= 95:
            votes.append(("Bollinger Bands", -1, "Price is touching the upper band - fall DOWN likely"))
        elif b >= 55:
            votes.append(("Bollinger Bands", 1, "Price is in the upper half of the band"))
        elif b <= 45:
            votes.append(("Bollinger Bands", -1, "Price is in the lower half of the band"))
        else:
            votes.append(("Bollinger Bands", 0, "Price is in the middle of the band - no vote"))

    # 6) Last candle momentum
    last = candles[-1]
    body = last["c"] - last["o"]
    rng = last["h"] - last["l"]
    if rng > 0:
        strength = abs(body) / rng
        if body > 0 and strength > 0.6:
            votes.append(("Last candle", 1, "Last candle was a strong green candle"))
        elif body < 0 and strength > 0.6:
            votes.append(("Last candle", -1, "Last candle was a strong red candle"))
        else:
            votes.append(("Last candle", 0, "Last candle was weak / indecisive - no vote"))

    score = sum(v[1] for v in votes)
    max_score = sum(abs(v[1]) for v in votes) or 1
    if score == 0:
        return "NO TRADE", 50, votes
    direction = "UP" if score > 0 else "DOWN"
    confidence = 50 + int(45 * abs(score) / max_score)
    return direction, confidence, votes


def backtest(candles, limit=120):
    """Run the same logic on past candles. Returns (wins, total) for the
    most recent `limit` real trades (flat/dead candles are skipped, so on
    weekends it automatically reaches back to the last active session)."""
    results = []
    for i in range(40, len(candles) - 1):
        nxt = candles[i + 1]
        if nxt["c"] == nxt["o"]:
            continue  # flat candle - no real move to predict
        direction, _, _ = get_signal(candles[: i + 1])
        if direction == "NO TRADE":
            continue
        actual = "UP" if nxt["c"] > nxt["o"] else "DOWN"
        results.append(1 if actual == direction else 0)
    results = results[-limit:]
    return sum(results), len(results)


def analyse(asset, tf_label):
    symbol = ASSETS[asset]
    interval, rng = TIMEFRAMES[tf_label]
    candles = fetch_candles(symbol, interval, rng)
    note = ""
    # Yahoo gives no real 1-minute candles for forex/gold (all flat) -
    # fall back to 2-minute candles so the signal uses real movement.
    moving = sum(1 for c in candles if c["h"] != c["l"])
    if interval == "1m" and moving < 30:
        candles = fetch_candles(symbol, "2m", "5d")
        note = ("Free data has no real 1-minute candles for this pair, "
                "so this signal was built from 2-minute candles.")
    if len(candles) < 40:
        raise ValueError("Not enough candle data right now (market may be closed).")
    direction, confidence, votes = get_signal(candles)
    wins, total = backtest(candles)
    # Dead market check: last 3 candles did not move at all (weekend/closed)
    flat = all(c["h"] == c["l"] for c in candles[-3:])
    return {
        "market_flat": flat, "note": note,
        "recent_closes": [round(c["c"], 5) for c in candles[-25:]],
        "asset": asset, "timeframe": tf_label,
        "last_price": candles[-1]["c"],
        "direction": direction, "confidence": confidence,
        "votes": [{"name": n, "vote": ("UP" if w > 0 else "DOWN" if w < 0 else "-"),
                   "reason": r} for n, w, r in votes],
        "backtest_wins": wins, "backtest_total": total,
        "backtest_pct": round(100 * wins / total) if total else None,
    }


# ---------------------------------------------------------------- web page
PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Quotex UP/DOWN Signal Tool</title>
<style>
 body{font-family:Arial,sans-serif;background:#0d1117;color:#e6edf3;margin:0;padding:20px}
 .box{max-width:640px;margin:auto;background:#161b22;border:1px solid #30363d;border-radius:12px;padding:20px}
 h1{font-size:20px;margin:0 0 4px} .sub{color:#8b949e;font-size:13px;margin-bottom:16px}
 select,button{width:100%;padding:12px;margin:6px 0;border-radius:8px;border:1px solid #30363d;background:#0d1117;color:#e6edf3;font-size:15px}
 button{background:#0066cc;font-weight:bold;cursor:pointer;border:none}
 .up{color:#2ea043}.down{color:#f85149}.wait{color:#d29922}
 .big{font-size:44px;font-weight:bold;text-align:center;margin:10px 0}
 .conf{text-align:center;font-size:16px;margin-bottom:6px}
 .bar{height:10px;background:#30363d;border-radius:5px;overflow:hidden;margin-bottom:14px}
 .bar div{height:100%}
 table{width:100%;border-collapse:collapse;font-size:13px}
 td,th{padding:7px;border-bottom:1px solid #21262d;text-align:left}
 .warn{background:#2d1b00;border:1px solid #d29922;color:#f0c674;border-radius:8px;padding:10px;font-size:13px;margin-top:16px}
 .stat{text-align:center;color:#8b949e;font-size:14px}
</style></head><body><div class="box">
<h1>📈 Quotex UP / DOWN Signal Tool</h1>
<div class="sub">Real market data + 6 indicators vote on the next candle. Free, no API key.</div>
<form method="get" action="/">
 <select name="asset">{assets}</select>
 <select name="tf">{tfs}</select>
 <label style="font-size:13px;color:#8b949e"><input type="checkbox" name="useai" value="1" style="width:auto"> 🤖 Also ask <b>Gemini AI</b> about this data</label>
 <input type="password" name="gkey" placeholder="Paste free Gemini key (once) - aistudio.google.com/apikey" style="width:100%;padding:10px;margin:6px 0;border-radius:8px;border:1px solid #30363d;background:#0d1117;color:#e6edf3">
 <button type="submit">Get Signal</button>
</form>
{result}
<div class="warn">⚠️ <b>Honest warning:</b> No tool can predict the market for sure - this is a
helper, not a guarantee. Quotex <b>OTC</b> pairs are priced by Quotex itself, so use
<b>real pairs</b> (no "OTC" in the name). Test on demo first. Never risk money you cannot lose.</div>
</div></body></html>"""


def render(asset=None, tf_label="1 minute", use_ai=False, page_key=None):
    assets_html = "".join(
        f'<option {"selected" if a == asset else ""}>{a}</option>' for a in ASSETS)
    tfs_html = "".join(
        f'<option {"selected" if t == tf_label else ""}>{t}</option>' for t in TIMEFRAMES)
    result = ""
    if asset:
        try:
            d = analyse(asset, tf_label)
            cls = "up" if d["direction"] == "UP" else "down" if d["direction"] == "DOWN" else "wait"
            arrow = "⬆ UP" if d["direction"] == "UP" else "⬇ DOWN" if d["direction"] == "DOWN" else "⏸ NO TRADE"
            rows = "".join(
                f'<tr><td>{v["name"]}</td><td>{v["vote"]}</td><td>{v["reason"]}</td></tr>'
                for v in d["votes"])
            bt = (f'Backtest on past candles: <b>{d["backtest_wins"]}/{d["backtest_total"]}'
                  f' correct ({d["backtest_pct"]}%)</b>') if d["backtest_total"] else "Backtest: not enough data"
            ai_html = ""
            if use_ai:
                key = gemini.get_key(page_key)
                if not key:
                    ai_html = ('<div style="text-align:center;color:#d29922;font-size:13px;margin:8px 0">'
                               '🤖 No Gemini key found. Get a free key at aistudio.google.com/apikey '
                               'and paste it in the key box.</div>')
                else:
                    try:
                        summary = (f'Asset: {d["asset"]}, timeframe: {d["timeframe"]}. '
                                   f'Last price: {d["last_price"]}. '
                                   f'Recent closes, oldest first: {d["recent_closes"]}. '
                                   f'Indicator votes: '
                                   + "; ".join(f'{v["name"]}: {v["vote"]} ({v["reason"]})' for v in d["votes"])
                                   + f'. Indicator signal: {d["direction"]} at {d["confidence"]}% confidence.')
                        g = gemini.ask_about_data(summary, key)
                        gc = "up" if g["direction"] == "UP" else "down"
                        agree = g["direction"] == d["direction"]
                        ai_html = (f'<div class="big {gc}" style="font-size:28px">🤖 Gemini AI: '
                                   f'{"⬆ UP" if g["direction"]=="UP" else "⬇ DOWN"} ({g["confidence"]}%)</div>'
                                   f'<div style="text-align:center;font-size:14px">'
                                   + ('✅ <b>Gemini and the indicators AGREE</b> — stronger signal'
                                      if agree else
                                      '⚠️ <b>Gemini and the indicators DISAGREE</b> — safer to WAIT')
                                   + '</div><div style="text-align:center;color:#8b949e;font-size:13px;margin:6px 0">'
                                   + " • ".join(g["reasons"]) + '</div>')
                    except Exception as e:
                        ai_html = (f'<div style="text-align:center;color:#d29922;font-size:13px;margin:8px 0">'
                                   f'🤖 Gemini call failed: {e}</div>')
            if d.get("note"):
                flatwarn = f'<div class="warn">ℹ️ {d["note"]}</div>'
            else:
                flatwarn = ""
            flatwarn += ('<div class="warn">⚠️ The last candles are not moving at all - '
                        'this market looks <b>closed right now</b> (forex is closed on weekends). '
                        'Treat this signal as a demo only.</div>') if d["market_flat"] else ""
            result = flatwarn + f"""
 <div class="big {cls}">{arrow}</div>
 <div class="conf">Next {d['timeframe']} candle for <b>{d['asset']}</b> &nbsp;|&nbsp;
 Confidence: <b>{d['confidence']}%</b> &nbsp;|&nbsp; Last price: {d['last_price']}</div>
 <div class="bar"><div style="width:{d['confidence']}%;background:{'#2ea043' if cls=='up' else '#f85149' if cls=='down' else '#d29922'}"></div></div>
 <div class="stat">{bt}</div>
 {ai_html}
 <table><tr><th>Indicator</th><th>Vote</th><th>Reason</th></tr>{rows}</table>"""
        except Exception as e:
            result = f'<div class="big wait">Error</div><div class="conf">{e}</div>'
    return PAGE.replace("{assets}", assets_html).replace("{tfs}", tfs_html).replace("{result}", result)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        if parsed.path == "/api":
            try:
                d = analyse(qs.get("asset", ["EUR/USD"])[0], qs.get("tf", ["1 minute"])[0])
                body = json.dumps(d, indent=2).encode()
                ctype = "application/json"
            except Exception as e:
                body = json.dumps({"error": str(e)}).encode()
                ctype = "application/json"
        else:
            asset = qs.get("asset", [None])[0]
            tf_label = qs.get("tf", ["1 minute"])[0]
            body = render(asset, tf_label,
                          use_ai=qs.get("useai", [""])[0] == "1",
                          page_key=qs.get("gkey", [None])[0]).encode()
            ctype = "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.end_headers()
        self.wfile.write(body)


def main():
    print(f"Signal tool running at http://localhost:{PORT}")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
