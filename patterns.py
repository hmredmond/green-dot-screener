"""Time-of-day patterns: is there a regular sell-off then recovery, and could it be traded?

US shares are grouped by New York session time and labelled in UK time (New York + 5 hours).
For a few weeks in March and around the end of October the UK time is one hour earlier."""
import datetime as dt, json, math, pathlib, statistics as st, time, urllib.request
from collections import Counter
from zoneinfo import ZoneInfo

HERE = pathlib.Path(__file__).resolve().parent
NY, UK = ZoneInfo("America/New_York"), ZoneInfo("Europe/London")
DROP = 0.005      # a sell-off means at least 0.5% below the open
COST = 0.001      # assumed cost of buying and selling once (spread and fees)

def intraday(sym, iv, days):
    """{day: [open, close of bar 1, close of bar 2, ...]} for complete days only."""
    f = HERE / "cache" / f"{sym}.{iv}.json"; f.parent.mkdir(exist_ok=True)
    if f.exists() and time.time() - f.stat().st_mtime < 20 * 3600: return json.loads(f.read_text())
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range={days}d&interval={iv}"
    for k in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            r = json.load(urllib.request.urlopen(req, timeout=30))["chart"]["result"][0]; break
        except Exception:
            if k == 2: raise
            time.sleep(2 * (k + 1))
    q = r["indicators"]["quote"][0]; coin = sym.endswith("-USD"); z = UK if coin else NY
    step = {"60m": 60, "15m": 15}[iv]; first, length = (0, 1440) if coin else (570, 390)
    want = math.ceil(length / step); d = {}
    for t, o, c in zip(r["timestamp"], q["open"], q["close"]):
        if o is None or c is None: continue
        x = dt.datetime.fromtimestamp(t, z); m = x.hour * 60 + x.minute - first
        if 0 <= m < length and m % step == 0: d.setdefault(str(x.date()), {})[m // step] = (o, c)
    today = str(dt.datetime.now(z).date())
    out = {k: [float(f"{v[0][0]:.6g}")] + [float(f"{v[i][1]:.6g}") for i in range(want)]
           for k, v in d.items() if len(v) == want and k != today}
    f.write_text(json.dumps(out)); return out

def clock(i, coin):
    m = i * 60 if coin else 870 + min(i * 60, 390)            # 14:30 UK open
    return f"{m // 60 % 24:02d}:{m % 60:02d}"

def tstat(v):
    s = st.stdev(v) if len(v) > 2 else 0
    return st.mean(v) / (s / math.sqrt(len(v))) if s else 0

def timing(sym, name):
    coin = sym.endswith("-USD"); D = intraday(sym, "60m", 729); ks = sorted(D)
    if len(ks) < 200: return None
    P = [D[k] for k in ks]; n = len(P); h = n // 2; w = len(P[0])
    def shape(p, s):                 # s=1: fell then won back half or more. s=-1: the mirror image
        x = min(s * (v / p[0] - 1) for v in p)
        return x <= -DROP and s * (p[-1] / p[0] - 1) >= x / 2
    dip, fade = sum(shape(p, 1) for p in P) / n, sum(shape(p, -1) for p in P) / n
    lows = [min(range(w), key=p.__getitem__) for p in P if shape(p, 1)]
    top = max(range(w), key=lows.count) if lows else 0
    best = None
    for i in range(w - 1):
        for j in range(i + 1, w):
            t = tstat([p[j] / p[i] - 1 for p in P[:h]])
            if best is None or t > best[0]: best = (t, i, j)
    _, i, j = best; E = [p[j] / p[i] - 1 for p in P[:h]]; L = [p[j] / p[i] - 1 for p in P[h:]]
    grid = []                        # every buy/sell pair: average, share of days up, average in each half
    for a in range(w - 1):
        for b in range(a + 1, w):
            v = [p[b] / p[a] - 1 for p in P]
            grid.append([round(st.mean(v), 6), round(sum(x > 0 for x in v) / n, 3), round(st.mean(v[:h]), 6), round(st.mean(v[h:]), 6)])
    row = dict(grid=grid, sym=sym, name=name, days=n, low=clock(top, coin), lowp=lows.count(top) / max(1, len(lows)), dip=dip, fade=fade,
               buy=clock(i, coin), sell=clock(j, coin), early=st.mean(E), late=st.mean(L), lwin=sum(x > 0 for x in L) / len(L),
               net=st.mean(L) - COST, t=round(tstat(L), 2))
    ev = dict(picked=list(zip(ks[h:], L)), coin=coin, mid=h, ks=ks, P=P)
    return row, ev

def recent(sym):
    D = intraday(sym, "15m", 59); return [D[k] for k in sorted(D)]

def job(a):                      # one ticker, run in a separate process
    sym, name = a; r = f = None; err = ""
    try: r = timing(sym, name)
    except Exception as e: err = f"{sym}: {e}"
    try: f = None if sym.endswith("-USD") else recent(sym)
    except Exception: pass
    return r, f, err

def by_day(pairs):
    """Average each day across tickers first: they move together, so days are the real sample."""
    d = {}
    for k, v in pairs: d.setdefault(k, []).append(v)
    return [st.mean(v) for v in d.values()]

def summary(got, fine):
    rows = [x[0] for x in got]; evs = [x[1] for x in got if not x[1]["coin"]]; ev = []
    def add(label, x, base=None):
        if len(x) < 30: return
        r = [v for _, v in x]
        ev.append(dict(label=label, n=len(r), win=sum(v > 0 for v in r) / len(r), avg=st.mean(r), norm=base,
                       net=st.mean(r) - COST, t=tstat(by_day(x))))
    add("Each ticker's best buy and sell times, second half", [t for x in got for t in x[1]["picked"]])
    for i in range(1, 7):
        a = [(k, p[-1] / p[i] - 1, p[i] / p[0] - 1) for e in evs for k, p in zip(e["ks"], e["P"])]
        add(f"Down 0.5% or more at {clock(i, 0)}: buy, sell at 21:00", [(k, r) for k, r, d in a if d <= -DROP],
            st.mean(r for _, r, _ in a))
    path = lambda Ps: [round(st.mean(p[i] / p[0] - 1 for p in Ps), 6) for i in range(len(Ps[0]))]
    curve = [dict(name="First half", step=60, y=path([p for e in evs for p in e["P"][:e["mid"]]])),
             dict(name="Second half", step=60, y=path([p for e in evs for p in e["P"][e["mid"]:]]))]
    f = [p for ps in fine for p in ps]
    if f: curve.append(dict(name="Last 60 days", step=15, y=path(f)))
    ks = sorted(k for e in evs for k in (e["ks"][0], e["ks"][-1]))
    return dict(ev=ev, curve=curve, n=len(rows), dip=st.mean(r["dip"] for r in rows), fade=st.mean(r["fade"] for r in rows),
                up=sum(r["late"] > 0 for r in rows), paid=sum(r["net"] > 0 for r in rows), strong=sum(r["t"] >= 2 for r in rows), days=max(r["days"] for r in rows),
                lows=Counter(r["low"] for r in rows if r["low"] and not r["sym"].endswith("-USD")).most_common(3),
                start=ks[0], end=ks[-1])
