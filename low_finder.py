#!/usr/bin/env python3
"""Low-finder: WaveTrend green-dot scanner + backtest.

  python3 low_finder.py scan NVDA SMCI HOOD        # current state (weekly)
  python3 low_finder.py history NVDA               # every past dot and what followed
  python3 low_finder.py backtest [TICKERS...]      # dots vs. an average week
Options: --interval 1wk|1d   --line -53
Standard library only. Prices: Yahoo Finance (unofficial feed). Not financial advice.
"""
import argparse, bisect, datetime as dt, json, math, statistics as st, time, urllib.request

UNIVERSE = ("SPY QQQ DIA IWM AAPL MSFT AMZN GOOGL META NVDA AMD INTC TSLA JPM BAC C WFC XOM CVX KO PEP WMT "
            "DIS NKE PFE JNJ BA CAT GE F T VZ NFLX SBUX MCD HD PYPL BABA SNAP SMCI BTC-USD ETH-USD").split()

def fetch(sym, interval="1wk"):
    p2 = int(time.time())
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
           f"?period1=1104537600&period2={p2}&interval={interval}")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    r = json.load(urllib.request.urlopen(req, timeout=30))["chart"]["result"][0]
    q = r["indicators"]["quote"][0]
    off = r["meta"].get("gmtoffset", 0)
    bars = {}
    for t, o, h, l, c in zip(r["timestamp"], q["open"], q["high"], q["low"], q["close"]):
        if None in (o, h, l, c): continue
        d = dt.datetime.fromtimestamp(t + off, dt.timezone.utc).date()
        if interval == "1wk": d -= dt.timedelta(days=d.weekday())
        if d in bars:  # Yahoo may append a separate live quote to the current bar
            b = bars[d]; bars[d] = (d, b[1], max(b[2], h), min(b[3], l), c)
        else: bars[d] = (d, o, h, l, c)
    return [bars[k] for k in sorted(bars)]

def drop_open_bar(b, interval, coin=False, today=None):
    """Remove the bar still being formed: its dot can vanish before the close."""
    today = today or dt.datetime.now(dt.timezone.utc).date()
    span = (7 if coin else 5) if interval == "1wk" else 1   # a share's week is finished by Saturday
    return b[:-1] if b and today < b[-1][0] + dt.timedelta(days=span) else b

def ema(x, n):
    a, out = 2 / (n + 1), []
    for v in x: out.append(v if not out else a * v + (1 - a) * out[-1])
    return out

def sma(x, n):
    return [None if i < n - 1 or None in x[i-n+1:i+1] else sum(x[i-n+1:i+1]) / n for i in range(len(x))]

def rsi(c, n=14):
    out, up, dn = [None] * len(c), 0, 0
    for i in range(1, len(c)):
        ch = c[i] - c[i-1]; u, d = max(ch, 0), max(-ch, 0)
        if i <= n:
            up += u / n; dn += d / n
            if i < n: continue
        else: up, dn = (up*(n-1)+u)/n, (dn*(n-1)+d)/n
        out[i] = 100 if dn == 0 else 100 - 100 / (1 + up / dn)
    return out

def wavetrend(b, ch=9, avg=12, ma=3):
    src = [(x[2] + x[3] + x[4]) / 3 for x in b]
    e = ema(src, ch); d = ema([abs(s - m) for s, m in zip(src, e)], ch)
    w1 = ema([0 if k == 0 else (s - m) / (.015 * k) for s, m, k in zip(src, e, d)], avg)
    return w1, sma(w1, ma)

def stoch_rsi(c, n=14, k=3):
    r = rsi([math.log(x) for x in c], n); raw = [None] * len(r)
    for i in range(len(r)):
        w = r[max(0, i-n+1):i+1]
        if len(w) == n and None not in w:
            lo, hi = min(w), max(w); raw[i] = 0 if hi == lo else 100 * (r[i] - lo) / (hi - lo)
    return sma(raw, k)

def dots(w1, w2, line, warm=30):
    """Green dot: wave 1 crosses above wave 2 while wave 2 is at/below the dot level (-53 on his chart; the white line is drawn at -40)."""
    return [i for i in range(warm, len(w1)) if w1[i-1] < w2[i-1] and w1[i] >= w2[i] and w2[i] <= line]

def fwd(b, i, n):  # enter at the next bar's open, exit n bars later at the close
    return b[i+n][4] / b[i+1][1] - 1 if i + n < len(b) else None

def cmd_scan(syms, iv, line):
    print(f"{'ticker':9}{'price':>10}{'wave':>8}{'RSI':>6}  state ({iv}, dot level {line:g})")
    for s in syms:
        b = fetch(s, iv); closed = drop_open_bar(b, iv, s.endswith("-USD")); live = len(closed) < len(b)
        w1, w2 = wavetrend(b); n = len(closed) - 1
        d = dots(w1, w2, line)
        if n in d: msg = f"GREEN DOT, confirmed (bar of {b[n][0]})"
        elif live and len(b)-1 in d: msg = "green dot forming, NOT confirmed until the bar closes"
        elif w2[-1] <= line: msg = "below dot level, " + ("wave turned up" if w1[-1] > w2[-1] else "no dot yet")
        else: msg = "above dot level"
        print(f"{s:9}{b[-1][4]:10.2f}{w2[-1]:8.1f}{rsi([x[4] for x in b])[-1]:6.1f}  {msg}")

def cmd_history(syms, iv, line):
    for s in syms:
        b = drop_open_bar(fetch(s, iv), iv); w1, w2 = wavetrend(b)
        print(f"\n{s}: date, wave, close, then +4 / +13 / +26 bars, worst dip within 13 bars")
        for i in dots(w1, w2, line):
            f = [fwd(b, i, n) for n in (4, 13, 26)]
            nxt = b[i+1:i+14]; dip = min(x[3] for x in nxt) / nxt[0][1] - 1 if nxt else None
            p = lambda v: "     --" if v is None else f"{v:+7.1%}"
            print(f"{b[i][0]}  {w2[i]:6.1f} {b[i][4]:9.2f}  " + " ".join(map(p, f)) + "  | " + p(dip))

def cmd_backtest(syms, iv, line):
    H = (4, 13, 26); ex = {h: [] for h in H}; raw = {h: [] for h in H}; base = {h: [] for h in H}
    dips, false_low, used, last = [], 0, 0, None
    for s in syms:
        try: b = drop_open_bar(fetch(s, iv), iv)
        except Exception as e: print("skipped", s, e); continue
        if len(b) < 150: continue
        used += 1; w1, w2 = wavetrend(b); sig = dots(w1, w2, line)
        for h in H:
            allr = [fwd(b, i, h) for i in range(30, len(b) - h)]; mu = st.mean(allr); base[h] += allr
            for i in sig:
                r = fwd(b, i, h)
                if r is not None: raw[h].append(r); ex[h].append((b[i][0], r - mu))
        for i in sig:
            if i + 13 < len(b):
                dips.append(min(x[3] for x in b[i+1:i+14]) / b[i+1][1] - 1)
                false_low += min(x[3] for x in b[i+1:i+14]) < min(x[3] for x in b[max(0, i-12):i+1])
        time.sleep(.15)
    print(f"{used} tickers, {iv} bars since 2005, dot level {line:g}")
    print("hold   dots  win%  win%(any bar)  median  median(any)  mean edge  t-stat*")
    for h in H:
        m = {}
        for d, e in ex[h]: m.setdefault((d.year, (d.month-1)//3), []).append(e)
        q = [st.mean(v) for v in m.values()]; t = st.mean(q) / (st.stdev(q) / math.sqrt(len(q)))
        w = lambda a: 100 * sum(x > 0 for x in a) / len(a)
        print(f"{h:3}  {len(raw[h]):6} {w(raw[h]):5.1f} {w(base[h]):11.1f} {st.median(raw[h]):+11.1%} "
              f"{st.median(base[h]):+10.1%} {st.mean(e for _, e in ex[h]):+11.1%} {t:9.2f}")
    print(f"After a dot, price made a LOWER low within 13 bars {100*false_low/len(dips):.0f}% of the time; "
          f"median worst dip {st.median(dips):.1%}")
    print("* edge vs the same ticker's average bar; dots grouped by quarter since they cluster in sell-offs")

if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("cmd", choices=["scan", "history", "backtest"]); a.add_argument("tickers", nargs="*")
    a.add_argument("--interval", default="1wk", choices=["1wk", "1d"]); a.add_argument("--line", type=float, default=-53)
    x = a.parse_args()
    {"scan": cmd_scan, "history": cmd_history, "backtest": cmd_backtest}[x.cmd](
        [t.upper() for t in x.tickers] or UNIVERSE, x.interval, x.line)
