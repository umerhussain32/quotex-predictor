"""
Quotex LIVE Screen Signal Tool
------------------------------
Reads the candles straight from the Quotex chart ON YOUR SCREEN.

How it works:
  1. You open Quotex in your browser and show the chart.
  2. This tool takes a screenshot (only on YOUR computer, nothing is uploaded).
  3. You click the top-left and bottom-right corners of the candle area.
  4. The tool finds every green/red candle in that area from the pixels,
     rebuilds the price movement, runs the same 6 indicators as app.py,
     and shows the UP / DOWN signal for the next candle.
  5. "LIVE mode" repeats this every few seconds automatically.

Needs:  pip install pillow     (run.bat does this for you)
Run:    python live_app.py     then open http://localhost:8001

Honest note: reading candles from pixels works best when the chart is
zoomed so 40+ candles are visible, with normal green/red candles on a
dark background. It reads candle SHAPES, not the price numbers - if you
type the top and bottom prices shown on the chart's right axis, it will
also estimate the live price from the candle position.
"""

import io
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from PIL import ImageGrab, Image

import app as core  # reuse indicators + signal logic from app.py
import gemini

PORT = 8001


# ------------------------------------------------------------ candle reading
def is_green(r, g, b):
    return g > r + 35 and g > b + 15


def is_red(r, g, b):
    return r > g + 35 and r > b + 15


def extract_candles(img):
    """Find green/red candles in a cropped chart image.
    Returns candles as dicts with o/h/l/c in 'pixel price' units
    (bigger = higher on screen = higher price)."""
    img = img.convert("RGB")
    w, h = img.size
    px = img.load()

    # For every x column: does it contain candle-coloured pixels?
    col_has = []
    for x in range(w):
        found = False
        for y in range(h):
            r, g, b = px[x, y]
            if is_green(r, g, b) or is_red(r, g, b):
                found = True
                break
        col_has.append(found)

    # Group touching columns into candle clusters (allow 1px gaps)
    clusters = []
    x = 0
    while x < w:
        if col_has[x]:
            start = x
            gap = 0
            while x < w and (col_has[x] or gap < 2):
                gap = 0 if col_has[x] else gap + 1
                x += 1
            clusters.append((start, x - gap))
        else:
            x += 1
    clusters = [c for c in clusters if c[1] - c[0] >= 2]

    candles = []
    for (x1, x2) in clusters:
        pts = []  # (y, is_green)
        for x in range(x1, x2):
            for y in range(h):
                r, g, b = px[x, y]
                if is_green(r, g, b):
                    pts.append((y, True))
                elif is_red(r, g, b):
                    pts.append((y, False))
        if len(pts) < 8:
            continue
        greens = sum(1 for _, gr in pts if gr)
        green_candle = greens >= len(pts) / 2
        top = min(y for y, _ in pts)       # highest price (wick top)
        bottom = max(y for y, _ in pts)    # lowest price (wick bottom)

        # Body = rows where most of the candle's width is coloured
        width = x2 - x1
        row_counts = {}
        for x in range(x1, x2):
            for y in range(h):
                r, g, b = px[x, y]
                if is_green(r, g, b) or is_red(r, g, b):
                    row_counts[y] = row_counts.get(y, 0) + 1
        body_rows = [y for y, n in row_counts.items() if n >= max(2, width * 0.6)]
        if not body_rows:
            continue
        b_top, b_bot = min(body_rows), max(body_rows)

        # Convert screen y to price-like value (up = bigger)
        def val(y):
            return float(h - y)
        if green_candle:   # price went UP: open at body bottom, close at body top
            o, c = val(b_bot), val(b_top)
        else:              # price went DOWN
            o, c = val(b_top), val(b_bot)
        candles.append({"t": 0, "o": o, "h": val(top), "l": val(bottom), "c": c})
    return candles


def analyse_screen(region, top_price=None, bottom_price=None,
                   use_gemini=False, page_key=None):
    shot = ImageGrab.grab()
    x1, y1, x2, y2 = region
    crop = shot.crop((x1, y1, x2, y2))
    candles = extract_candles(crop)
    if len(candles) < 40:
        return {"error": f"I could only read {len(candles)} candles in that area. "
                         "Zoom the chart out so 40 or more candles are visible, "
                         "and select only the candle area (not the price axis)."}
    direction, confidence, votes = core.get_signal(candles)
    out = {
        "candles_read": len(candles),
        "direction": direction,
        "confidence": confidence,
        "votes": [{"name": n, "vote": ("UP" if s > 0 else "DOWN" if s < 0 else "-"),
                   "reason": r} for n, s, r in votes],
    }
    if top_price is not None and bottom_price is not None and top_price != bottom_price:
        h = crop.size[1]
        last_close_val = candles[-1]["c"]            # 0..h pixel value
        frac = last_close_val / h                    # 0 bottom, 1 top
        out["estimated_price"] = round(bottom_price + frac * (top_price - bottom_price), 5)
    if use_gemini:
        key = gemini.get_key(page_key)
        if not key:
            out["gemini_error"] = ("No Gemini key found. Get a free key at "
                                   "aistudio.google.com/apikey and paste it in the key box.")
        else:
            try:
                buf = io.BytesIO()
                crop.save(buf, "PNG")
                out["gemini"] = gemini.ask_about_image(buf.getvalue(), key)
            except Exception as e:
                out["gemini_error"] = f"Gemini call failed: {e}"
    return out


# ------------------------------------------------------------ web page
PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Quotex LIVE Screen Signal</title>
<style>
 body{font-family:Arial,sans-serif;background:#0d1117;color:#e6edf3;margin:0;padding:20px}
 .box{max-width:900px;margin:auto;background:#161b22;border:1px solid #30363d;border-radius:12px;padding:20px}
 h1{font-size:20px;margin:0 0 4px}.sub{color:#8b949e;font-size:13px;line-height:1.5}
 button{padding:11px 16px;margin:6px 4px 6px 0;border-radius:8px;border:none;background:#0066cc;color:#fff;font-weight:bold;cursor:pointer;font-size:14px}
 button.grey{background:#30363d}
 input{padding:9px;border-radius:8px;border:1px solid #30363d;background:#0d1117;color:#e6edf3;width:130px}
 #shot{max-width:100%;border:1px solid #30363d;border-radius:8px;cursor:crosshair;display:none}
 .big{font-size:42px;font-weight:bold;text-align:center;margin:8px 0}
 .up{color:#2ea043}.down{color:#f85149}.wait{color:#d29922}
 table{width:100%;border-collapse:collapse;font-size:13px}td,th{padding:7px;border-bottom:1px solid #21262d;text-align:left}
 .warn{background:#2d1b00;border:1px solid #d29922;color:#f0c674;border-radius:8px;padding:10px;font-size:13px;margin-top:14px;line-height:1.5}
 #status{color:#8b949e;font-size:13px;margin:8px 0}
</style></head><body><div class="box">
<h1>📺 Quotex LIVE Screen Signal</h1>
<div class="sub">1) Open Quotex and show the chart &nbsp; 2) Click <b>Capture my screen</b> &nbsp;
3) Click the <b>top-left</b> corner of the candle area, then the <b>bottom-right</b> corner &nbsp;
4) Click <b>Read candles &amp; give signal</b>. The screenshot never leaves your computer.</div>

<button onclick="capture()">📸 Capture my screen</button>
<button class="grey" onclick="toggleLive()" id="liveBtn">▶ Start LIVE mode (every 15s)</button>
<div id="status">No screenshot yet.</div>
<img id="shot">
<div style="margin-top:10px">
 Optional - for a price estimate, type the prices on the chart's right axis:
 top <input id="tp" type="number" step="any" placeholder="e.g. 1.0850">
 bottom <input id="bp" type="number" step="any" placeholder="e.g. 1.0800">
 <button onclick="analyse()">🔍 Read candles &amp; give signal</button>
</div>
<div style="margin-top:8px">
 <label><input type="checkbox" id="useai" style="width:auto"> 🤖 Also ask <b>Gemini AI</b> to read the chart</label>
 &nbsp; <input id="gkey" type="password" placeholder="Paste free Gemini key (once)" style="width:250px">
 <div class="sub">Free key: aistudio.google.com/apikey — it is saved only on your computer.</div>
</div>
<div id="result"></div>
<div class="warn">⚠️ <b>Honest warning:</b> this reads your screen to help you, it cannot see the
future. Next-candle direction is close to a coin toss in real tests (~50%), whatever any tool
promises. Use a demo account first and never risk money you cannot lose.</div>
</div>
<script>
let region=null, clickN=0, liveTimer=null;
const img=document.getElementById('shot'), statusEl=document.getElementById('status');
function capture(){
  statusEl.textContent='Capturing... (make sure the Quotex chart is visible on screen)';
  img.src='/capture?ts='+Date.now();
  img.onload=()=>{img.style.display='block';region=null;clickN=0;
    statusEl.textContent='Screenshot ready. Now click the TOP-LEFT corner of the candle area.';};
}
img.addEventListener('click',e=>{
  const rect=img.getBoundingClientRect();
  const x=Math.round((e.clientX-rect.left)*img.naturalWidth/rect.width);
  const y=Math.round((e.clientY-rect.top)*img.naturalHeight/rect.height);
  if(clickN==0){region=[x,y,0,0];clickN=1;statusEl.textContent='Top-left set ('+x+','+y+'). Now click the BOTTOM-RIGHT corner.';}
  else if(clickN==1){region[2]=x;region[3]=y;clickN=2;statusEl.textContent='Area selected: '+region.join(', ')+'. Now press "Read candles & give signal".';}
  else {clickN=0;region=[x,y,0,0];clickN=1;statusEl.textContent='Restarting selection. Top-left set, now click BOTTOM-RIGHT.';}
});
function analyse(){
  if(!region||clickN<2){statusEl.textContent='First capture the screen and click both corners of the candle area.';return;}
  const tp=parseFloat(document.getElementById('tp').value), bp=parseFloat(document.getElementById('bp').value);
  statusEl.textContent='Reading candles from your screen...';
  fetch('/analyse',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({region:region,top_price:isNaN(tp)?null:tp,bottom_price:isNaN(bp)?null:bp,
      use_gemini:document.getElementById('useai').checked,
      gemini_key:document.getElementById('gkey').value})})
  .then(r=>r.json()).then(show);
}
function show(d){
  const el=document.getElementById('result');
  if(d.error){el.innerHTML='<div class="big wait">⚠️</div><div style="text-align:center">'+d.error+'</div>';statusEl.textContent='Could not read the chart.';return;}
  const cls=d.direction=='UP'?'up':d.direction=='DOWN'?'down':'wait';
  const arrow=d.direction=='UP'?'⬆ UP':d.direction=='DOWN'?'⬇ DOWN':'⏸ NO TRADE';
  let rows=d.votes.map(v=>'<tr><td>'+v.name+'</td><td>'+v.vote+'</td><td>'+v.reason+'</td></tr>').join('');
  let ai='';
  if(d.gemini){
    const g=d.gemini, gc=g.direction=='UP'?'up':'down';
    const agree = g.direction==d.direction;
    ai='<div class="big '+gc+'" style="font-size:30px">🤖 Gemini AI: '+(g.direction=='UP'?'⬆ UP':'⬇ DOWN')+' ('+g.confidence+'%)</div>'
      +'<div style="text-align:center;font-size:15px">'+(agree?'✅ <b>Gemini and the indicators AGREE</b> — stronger signal':'⚠️ <b>Gemini and the indicators DISAGREE</b> — safer to WAIT')+'</div>'
      +'<div style="text-align:center;color:#8b949e;font-size:13px;margin:6px 0">'+g.reasons.join(' • ')+'</div>';
  } else if(d.gemini_error){
    ai='<div style="text-align:center;color:#d29922;font-size:13px;margin:8px 0">🤖 '+d.gemini_error+'</div>';
  }
  el.innerHTML='<div class="big '+cls+'">'+arrow+'</div>'
    +'<div style="text-align:center">Confidence '+d.confidence+'% &nbsp;|&nbsp; Candles read from screen: '+d.candles_read
    +(d.estimated_price?' &nbsp;|&nbsp; Estimated live price: <b>'+d.estimated_price+'</b>':'')+'</div>'
    +ai
    +'<table><tr><th>Indicator</th><th>Vote</th><th>Reason</th></tr>'+rows+'</table>';
  statusEl.textContent='Signal updated: '+new Date().toLocaleTimeString();
}
function toggleLive(){
  const btn=document.getElementById('liveBtn');
  if(liveTimer){clearInterval(liveTimer);liveTimer=null;btn.textContent='▶ Start LIVE mode (every 15s)';}
  else{analyse();liveTimer=setInterval(analyse,15000);btn.textContent='⏸ Stop LIVE mode';}
}
</script></div></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/capture"):
            shot = ImageGrab.grab()
            buf = io.BytesIO()
            shot.save(buf, "PNG")
            body, ctype = buf.getvalue(), "image/png"
        else:
            body, ctype = PAGE.encode(), "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path == "/analyse":
            n = int(self.headers.get("Content-Length", 0))
            req = json.loads(self.rfile.read(n) or b"{}")
            try:
                out = analyse_screen(req["region"], req.get("top_price"), req.get("bottom_price"),
                                     use_gemini=bool(req.get("use_gemini")),
                                     page_key=req.get("gemini_key"))
            except Exception as e:
                out = {"error": str(e)}
            body = json.dumps(out).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)


def main():
    print(f"LIVE screen signal tool running at http://localhost:{PORT}")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
