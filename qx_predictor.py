"""
Quotex TRUE-FEED Predictor (Playwright)
--------------------------------------
This is the real-data version:
  - It opens Quotex in a real browser window that IT controls (Playwright).
  - YOU log in yourself in that window (your password never touches code;
    the login is remembered on your PC for next time).
  - It listens to the SAME websocket feed Quotex uses for its chart, so it
    reads Quotex's OWN candle data - including OTC pairs - no photos,
    no Yahoo, no guessing from pixels.
  - As a backup it also reads the big price shown on the page every second
    and builds candles from that.
  - Every few seconds it runs the 6 indicators on those real candles and
    shows the UP / DOWN signal in a panel ON the Quotex page + here.

Setup (once):  run.bat choice 3 does it - it installs Playwright and its
browser. Then just:  python qx_predictor.py

Honest note (same as always): real data makes the INPUT true, it cannot
make the future certain. Next-candle direction stayed ~50% in 10,735
backtested trades. Use the demo account. Never risk money you cannot lose.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import qx_feed
import app as core

URL = "https://quotex.com/en/demo-trade"
TIMEFRAME_SECONDS = 60      # match the timeframe you pick on Quotex
MIN_CANDLES = 40            # indicators need at least this many candles
PROFILE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "qx_browser_profile")

STATE = {
    "candles": [],          # real candles captured from the Quotex feed
    "ticks": [],            # (t, price) from feed + page-price reader
    "frames": 0,
    "last_signal": None,
    "last_candle_t": None,
}

OVERLAY_JS = """
(text, color) => {
  let el = document.getElementById('qx-signal-panel');
  if (!el) {
    el = document.createElement('div');
    el.id = 'qx-signal-panel';
    el.style.cssText = 'position:fixed;top:70px;right:12px;z-index:999999;' +
      'padding:12px 16px;border-radius:10px;font-family:Arial;font-size:20px;' +
      'font-weight:bold;color:#fff;box-shadow:0 2px 12px rgba(0,0,0,.5)';
    document.body.appendChild(el);
  }
  el.style.background = color;
  el.textContent = text;
}
"""

# JS that finds the most likely "current price" text on the page:
# a number like 1.08543 / 89,123.45 shown big, in the chart half of the page.
PRICE_JS = """
() => {
  const re = /^\\d{1,7}[.,]\\d{2,6}$/;
  let best = null, bestScore = -1;
  for (const el of document.querySelectorAll('div,span,p,b,strong')) {
    if (el.children.length) continue;
    const t = (el.textContent || '').trim();
    if (!re.test(t)) continue;
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) continue;
    const fs = parseFloat(getComputedStyle(el).fontSize) || 12;
    const score = fs * 2 + (r.left > innerWidth * 0.35 ? 10 : 0);
    if (score > bestScore) { bestScore = score; best = t; }
  }
  return best;
}
"""


def on_frame(payload):
    STATE["frames"] += 1
    try:
        candles, ticks = qx_feed.parse_frame(payload)
    except Exception:
        return
    if candles:
        STATE["candles"] = qx_feed.merge_candles(STATE["candles"], candles)[-400:]
    for tk in ticks:
        STATE["ticks"].append((tk["t"], tk["price"]))


def attach(page):
    page.on("websocket", lambda ws: ws.on("framereceived", on_frame))


def all_candles():
    built = qx_feed.ticks_to_candles(STATE["ticks"], TIMEFRAME_SECONDS)
    merged = qx_feed.merge_candles(STATE["candles"], built)
    return merged[-200:]


def main():
    from playwright.sync_api import sync_playwright

    print("=" * 60)
    print(" Quotex TRUE-FEED Predictor")
    print(" A browser window will open on the Quotex DEMO platform.")
    print(" If a 'Verify you are human' box appears, click it yourself.")
    print(" If you land on the sign-in page, click 'Demo account' there")
    print(" (no login needed) - or log in yourself if you prefer.")
    print(" Then open the pair you want and keep that window open;")
    print(" signals appear ON the Quotex page + here.")
    print("=" * 60)

    with sync_playwright() as p:
        ctx = None
        for kwargs in ({"channel": "chrome"}, {"channel": "msedge"}, {}):
            try:
                ctx = p.chromium.launch_persistent_context(
                    PROFILE_DIR, headless=False, args=["--start-maximized"],
                    viewport=None, **kwargs)
                break
            except Exception:
                ctx = None
        if ctx is None:
            print("Could not open a browser. Run the setup in run.bat (choice 3) first.")
            return
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        ctx.on("page", attach)
        attach(page)
        try:
            page.goto(URL, timeout=60000)
        except Exception as e:
            print("Page load note:", e)

        last_dom_read = 0.0
        while True:
            time.sleep(1)
            # Is the browser still open?
            try:
                pages = ctx.pages
            except Exception:
                print("Browser closed. Bye!")
                break
            if not pages:
                print("Browser closed. Bye!")
                break
            page = pages[0]

            # Backup data source: read the price printed on the page
            if time.time() - last_dom_read >= 1:
                last_dom_read = time.time()
                try:
                    raw = page.evaluate(PRICE_JS)
                    if raw:
                        price = float(str(raw).replace(",", "."))
                        STATE["ticks"].append((int(time.time()), price))
                        STATE["ticks"] = STATE["ticks"][-5000:]
                except Exception:
                    pass

            candles = all_candles()
            if len(candles) < MIN_CANDLES:
                msg = (f"Reading Quotex feed... {len(candles)} candles so far "
                       f"(need {MIN_CANDLES}). Pick your pair and wait a few seconds.")
                if STATE["last_signal"] != msg:
                    STATE["last_signal"] = msg
                    print(msg)
                    try:
                        page.evaluate(OVERLAY_JS, [f"⏳ {len(candles)}/{MIN_CANDLES} candles", "#555"])
                    except Exception:
                        pass
                continue

            direction, confidence, votes = core.get_signal(candles)
            last = candles[-1]
            stamp = time.strftime("%H:%M:%S")
            if last["t"] != STATE["last_candle_t"] or True:
                line = (f"[{stamp}] Candles: {len(candles)} | last close {last['c']} "
                        f"| Signal: {direction} ({confidence}%)")
                if line != STATE["last_signal"]:
                    STATE["last_signal"] = line
                    print(line)
                    color = "#1a7f37" if direction == "UP" else "#b62324" if direction == "DOWN" else "#8a6d00"
                    arrow = "⬆ UP" if direction == "UP" else "⬇ DOWN" if direction == "DOWN" else "⏸ WAIT"
                    try:
                        page.evaluate(OVERLAY_JS, [f"{arrow}  {confidence}%", color])
                    except Exception:
                        pass


if __name__ == "__main__":
    main()
