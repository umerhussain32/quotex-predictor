"""
Quotex live-feed reader helpers (used by qx_predictor.py).

Quotex sends its chart data over a Socket.IO websocket. The frames are
text like:  42["some_event", {...data...}]
This module digs candle/tick data out of ANY such frame, tolerantly:
  - arrays of [time, open, high, low, close] (or close/high/low orders)
  - objects with time/price keys
  - plain tick objects with a price
It never guesses silently: every extracted item keeps its raw shape so
the caller can check what was really found.
"""

import json
import time


def _looks_like_ts(v):
    return isinstance(v, (int, float)) and 1_500_000_000 < v < 2_100_000_000


def _candle_from_array(a):
    """[t, n1, n2, n3, n4] -> candle dict, deciding which number is which
    by the rule high >= everything, low <= everything."""
    if len(a) < 5 or not _looks_like_ts(a[0]):
        return None
    nums = a[1:5]
    if not all(isinstance(x, (int, float)) for x in nums):
        return None
    hi, lo = max(nums), min(nums)
    rest = list(nums)
    # open = first number, close = last number in the original order
    o, c = nums[0], nums[-1]
    return {"t": int(a[0]), "o": float(o), "h": float(hi),
            "l": float(lo), "c": float(c)}


def _walk(obj, candles, ticks):
    if isinstance(obj, dict):
        keys = {k.lower() for k in obj}
        # tick-like object: has a price and a time
        price = None
        for k in ("price", "value", "close", "c"):
            if k in obj and isinstance(obj[k], (int, float)):
                price = obj[k]
                break
        tval = None
        for k in ("time", "timestamp", "t", "created_at"):
            if k in obj and _looks_like_ts(obj[k]):
                tval = obj[k]
                break
        if price is not None and tval is not None and len(keys) <= 8:
            ticks.append({"t": int(tval), "price": float(price)})
        # full candle object
        if {"open", "close", "high", "low"} <= keys and tval is not None:
            try:
                candles.append({"t": int(tval), "o": float(obj["open"]),
                                "h": float(obj["high"]), "l": float(obj["low"]),
                                "c": float(obj["close"])})
            except (TypeError, ValueError):
                pass
        for v in obj.values():
            _walk(v, candles, ticks)
    elif isinstance(obj, list):
        if obj and all(isinstance(x, (int, float)) for x in obj):
            cd = _candle_from_array(obj)
            if cd:
                candles.append(cd)
        else:
            for v in obj:
                _walk(v, candles, ticks)


def parse_frame(payload):
    """One websocket text frame -> (candles, ticks) found inside it."""
    candles, ticks = [], []
    if not isinstance(payload, str):
        return candles, ticks
    s = payload.strip()
    # Socket.IO packets often look like: 42["event", {...}]  or  451-["..."]
    start = s.find("[")
    if start == -1:
        start = s.find("{")
    if start == -1:
        return candles, ticks
    try:
        data = json.loads(s[start:])
    except (ValueError, TypeError):
        return candles, ticks
    _walk(data, candles, ticks)
    return candles, ticks


def merge_candles(base, new):
    """Merge candle lists by timestamp; newer data wins. Sorted by time."""
    by_t = {c["t"]: c for c in base}
    for c in new:
        by_t[c["t"]] = c
    return [by_t[t] for t in sorted(by_t)]


def ticks_to_candles(ticks, seconds=60):
    """Build candles of `seconds` length from a tick list [(t, price)]."""
    buckets = {}
    for t, price in ticks:
        b = int(t) // seconds * seconds
        if b not in buckets:
            buckets[b] = {"t": b, "o": price, "h": price, "l": price, "c": price}
        else:
            c = buckets[b]
            c["h"] = max(c["h"], price)
            c["l"] = min(c["l"], price)
            c["c"] = price
    return [buckets[b] for b in sorted(buckets)]
