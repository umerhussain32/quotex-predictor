"""
Gemini AI layer for the Quotex signal tools (BYOK - bring your own key).

Get a FREE key:  https://aistudio.google.com/apikey
Put it in ONE of these places (first one found wins):
  1. the key box on the tool's web page (saved to gemini_key.txt for you)
  2. a file named gemini_key.txt in this folder (paste the key, nothing else)
  3. the GEMINI_API_KEY environment variable

The key is only ever sent to Google's own API address from YOUR computer.
No pip installs needed - plain HTTPS.
"""

import base64
import json
import os
import urllib.request

MODEL = "gemini-2.5-flash"
KEY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gemini_key.txt")

PROMPT = (
    "You are a trading-chart analyst. Look at this candlestick chart and judge "
    "ONLY the most likely direction of the NEXT candle. Consider trend, momentum, "
    "support/resistance and the last few candles. "
    "Answer with ONLY a JSON object, no other text, in exactly this shape: "
    '{"direction": "UP" or "DOWN", "confidence": number 50-90, '
    '"reasons": ["short reason 1", "short reason 2", "short reason 3"]}'
)

TEXT_PROMPT = (
    "You are a trading analyst. Below is recent candlestick data (oldest first) "
    "and indicator readings for one asset. Judge ONLY the most likely direction "
    "of the NEXT candle. Answer with ONLY a JSON object, no other text, in "
    'exactly this shape: {"direction": "UP" or "DOWN", "confidence": number 50-90, '
    '"reasons": ["short reason 1", "short reason 2", "short reason 3"]}\n\nDATA:\n'
)


def get_key(page_key=None):
    if page_key and page_key.strip():
        key = page_key.strip()
        try:
            with open(KEY_FILE, "w") as f:
                f.write(key)
        except OSError:
            pass
        return key
    if os.environ.get("GEMINI_API_KEY"):
        return os.environ["GEMINI_API_KEY"].strip()
    if os.path.exists(KEY_FILE):
        with open(KEY_FILE) as f:
            k = f.read().strip()
            if k:
                return k
    return None


def _call_gemini(parts, key):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent?key={key}"
    body = json.dumps({"contents": [{"parts": parts}],
                       "generationConfig": {"temperature": 0.2}}).encode()
    req = urllib.request.Request(url, data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.loads(r.read().decode())
    text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
    out = json.loads(text.strip())
    if out.get("direction") not in ("UP", "DOWN"):
        raise ValueError("Gemini did not give an UP/DOWN answer.")
    out["confidence"] = max(50, min(95, int(out.get("confidence", 50))))
    out["reasons"] = [str(x) for x in out.get("reasons", [])][:4]
    return out


def ask_about_image(png_bytes, key):
    b64 = base64.b64encode(png_bytes).decode()
    parts = [{"text": PROMPT},
             {"inline_data": {"mime_type": "image/png", "data": b64}}]
    return _call_gemini(parts, key)


def ask_about_data(summary_text, key):
    return _call_gemini([{"text": TEXT_PROMPT + summary_text}], key)
