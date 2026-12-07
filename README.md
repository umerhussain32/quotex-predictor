# Quotex UP / DOWN Signal Tool

A small Python website that looks at **real market data** and votes on whether
the **next candle** will go UP or DOWN, using 6 well-known indicators:

1. Trend (EMA 9 vs EMA 21)
2. RSI (14)
3. MACD
4. Stochastic
5. Bollinger Bands
6. Last candle strength

It also **backtests itself** on past candles and shows its real win rate on
the page — no fake "95% accuracy" claims.

## How to run (Windows / any PC)

You only need **Python 3** installed. No pip installs, no API key.

- **Windows:** double-click `run.bat`
- **Any system:** `python app.py`

Then open **http://localhost:8000** in your browser, pick a pair
(EUR/USD, GBP/USD, BTC/USD, Gold...) and a timeframe (1 / 5 / 15 minutes),
and press **Get Signal**.

There is also a JSON API: `http://localhost:8000/api?asset=BTC/USD&tf=5 minutes`

## LIVE screen reader (`live_app.py`) — watches your Quotex chart

This one needs no market data and **no account of any kind**. It reads the
candles straight from your screen:

1. Run `run.bat` and choose **2** (it installs Pillow once), then open
   **http://localhost:8001**
2. Open Quotex in your browser and show the chart (works for OTC pairs too,
   because it reads YOUR chart, not outside data)
3. Click **Capture my screen**, then click the **top-left** and
   **bottom-right** corners of the candle area
4. Click **Read candles & give signal** — or start **LIVE mode** to repeat
   every 15 seconds

Tested: on a real chart image it read **80 out of 80 candles**, matched the
candle directions **79/80**, and gave the **same signal** as the raw data.

Tips: zoom the chart so **40+ candles** are visible, keep normal green/red
candles on the dark theme, and select only the candle area (not the price
axis). If you type the top/bottom prices from the right axis, it also
estimates the live price. Screenshots never leave your computer.

## Gemini AI second opinion (both tools)

Tick **"Also ask Gemini AI"** and the tool sends your chart picture
(live tool) or the candle data + indicator readings (data tool) to
Google's Gemini, which answers UP/DOWN with its own reasons. The page then
shows whether **Gemini and the indicators agree** (stronger signal) or
**disagree** (safer to wait).

It needs a **free** Gemini API key — get one in 1 minute at
**aistudio.google.com/apikey** and paste it into the key box once; it is
saved only on your computer (`gemini_key.txt`) and sent only to Google.

Honest note: Gemini reads the same chart you do — it is a second opinion
with explanations, not a crystal ball. It does not change the ~50%
next-candle reality.

## TRUE-FEED predictor (`qx_predictor.py`) — the strongest version

Run `run.bat` and choose **3** (first run installs Playwright + its
browser, needs internet). Or pick **3** in the .exe.

- It opens a real browser on the Quotex **demo platform** and listens to
  the **same websocket feed Quotex itself uses** — real Quotex candles,
  **OTC pairs included**. No photos, no outside data.
- The demo chart works **without any account** ($10,000 demo). If a
  "Verify you are human" box appears, click it. If you land on the
  sign-in page, click **"Demo account"** — or log in yourself; the tool
  never sees or stores your password.
- It also reads the price printed on the page every second as a backup.
- The signal appears in a coloured panel **on the Quotex page itself**
  and in the console window. It first shows "Reading Quotex feed... N/40
  candles" — when the count stops growing, tell us; that means your
  Quotex build sends data in a shape the reader must learn.

Data honesty: this fixes the INPUT (true Quotex data instead of photos
or Yahoo). It cannot fix the future — prediction accuracy is still the
~50% reality measured before.

## Honest limits — read this first

- **No tool can predict the market for sure.** In live tests this tool's
  backtest scored roughly **42–54%** depending on the pair and timeframe —
  close to a coin toss. Treat it as a second opinion, not a guarantee.
- **Quotex OTC pairs will NOT match.** Prices with "(OTC)" in the name are
  made by Quotex itself, so no outside data can follow them. Use it only
  with **real pairs** (no "OTC" in the name).
- **Forex is closed on weekends** — the tool detects flat candles and warns you.
- Free data has no real 1-minute candles for forex/gold, so for those pairs
  the 1-minute signal is built from 2-minute candles (the page tells you).
  Crypto (BTC/USD, ETH/USD) has true 1-minute data.
- **Test on a demo account first.** Never trade money you cannot afford to lose.
