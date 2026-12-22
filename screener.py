#!/usr/bin/env python3
"""Green-dot screener. Reads tickers.csv, writes report.html and report.csv.

  python3 screener.py                 # every ticker in tickers.csv
  python3 screener.py NVDA SMCI HOOD  # just these
Weekly bars; prices from Yahoo Finance (unofficial). A mechanical screen, not financial advice.
"""
import csv, datetime as dt, json, math, os, pathlib, statistics as st, sys, time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from low_finder import fetch, drop_open_bar, wavetrend, rsi, dots
from patterns import job, summary, intraday
from times import pack
from analysts import targets

HERE = pathlib.Path(__file__).resolve().parent
BUY, SELL, LINE = -53, 53, -40   # green dot level, red dot level, drawn white line
FRESH = 2                        # a dot counts as current for this many closed weeks
WARM = 30                        # weeks before the wave is drawn (same as TradingView)

def load(sym):
    d = HERE / "cache"; d.mkdir(exist_ok=True); f = d / f"{sym.replace('/', '_')}.json"
    if f.exists() and time.time() - f.stat().st_mtime < 4 * 3600:
        return [(dt.date.fromisoformat(x[0]), *x[1:]) for x in json.loads(f.read_text())]
    for k in range(3):
        try: b = fetch(sym); break
        except Exception:
            if k == 2: raise
            time.sleep(2 * (k + 1))
    f.write_text(json.dumps([(str(x[0]), *x[1:]) for x in b])); return b

def red_dots(w1, w2):
    return [i for i in range(WARM, len(w1)) if w1[i-1] > w2[i-1] and w1[i] <= w2[i] and w2[i] >= SELL]

def after(b, i): return b[i+13][4] / b[i+1][1] - 1          # change over the 13 weeks after a dot

def grade(good, n):
    """Colour for a track record: 2 in 3 or better is good, under half is poor, under 5 dots is too few to say."""
    return "few" if n < 5 else "good" if good / n >= 2 / 3 else "poor" if good / n < .5 else "mixed"

def record(b, n, g, r):
    G = [after(b, i) for i in g if i + 13 < n]; R = [after(b, i) for i in r if i + 13 < n]
    one = lambda v, w: dict(w=w, n=len(v), avg=st.mean(v) if v else None, c=grade(w, len(v)))
    return dict(g=one(G, sum(x > 0 for x in G)), r=one(R, sum(x < 0 for x in R)))   # a red dot worked if the price fell

def analyse(sym, name):
    b = load(sym); n = len(drop_open_bar(b, "1wk", sym.endswith("-USD")))   # signals use closed weeks only
    if n < WARM + 5: raise ValueError("not enough history")
    w1, w2 = wavetrend(b); price = b[-1][4]
    g = [i for i in dots(w1, w2, BUY, WARM) if i < n]; r = [i for i in red_dots(w1, w2) if i < n]
    trades = []
    for k, i in enumerate(g):
        t = dict(date=str(b[i][0]), gap=None if k == 0 else i - g[k-1], gain=None, g13=None, open=True, weeks=None, red=None, i=i)
        if i + 1 < len(b):
            e = b[i+1][1]; x = next((j for j in r if j > i and j + 1 < len(b)), None)
            t["open"] = x is None
            t["red"] = None if x is None else str(b[x][0])   # week of the red dot
            t["gain"] = (price if x is None else b[x+1][1]) / e - 1
            t["weeks"] = (len(b) - 1 if x is None else x + 1) - (i + 1)
            if i + 13 < n: t["g13"] = b[i+13][4] / e - 1
        trades.append(t)
    lg, lr = (g[-1] if g else -99), (r[-1] if r else -99)
    forming = len(b) > n and w1[n-1] < w2[n-1] and w1[-1] >= w2[-1] and w2[-1] <= BUY
    if n - 1 - lg < FRESH and lg > lr: sig, why = "BUY", f"Green dot, week of {b[lg][0]}"
    elif n - 1 - lr < FRESH and lr > lg: sig, why = "SELL", f"Red dot, week of {b[lr][0]}"
    elif forming: sig, why = "WATCH", "Green dot forming; can vanish before the week ends"
    elif w2[-1] <= BUY: sig, why = "WATCH", "Deeply oversold, no fresh dot"
    elif w2[-1] <= LINE: sig, why = "WATCH", "Below the white line, no fresh dot"
    else: sig, why = "IGNORE", "No current signal"
    row = dict(sym=sym, name=name, sig=sig, why=why, form=forming, new=sig in ("BUY", "SELL") and max(lg, lr) == n - 1, price=price, wave=round(w2[-1], 1),
               rsi=round(rsi([x[4] for x in b])[-1], 1), rec=record(b, n, g, r), dots=trades[-3:][::-1], done=next((t for t in reversed(trades) if t["red"]), None), n=len(g),
               since=n - 1 - lg if g else None, last=str(b[n-1][0]))
    k = max(0, len(b) - 262); f = lambda j: [float(f"{x[j]:.5g}") for x in b[k:]]      # last 5 years, for the charts
    row["_c"] = dict(w=[(x[0] - dt.date(1970, 1, 5)).days // 7 for x in b[k:]], o=f(1), h=f(2), l=f(3), c=f(4),
                     a=[round(x) for x in w1[k:]], b=[None if x is None else round(x, 1) for x in w2[k:]],
                     g=[i - k for i in g if i >= k], r=[i - k for i in r if i >= k], n=n - k, start=max(0, WARM - k))
    return row, b, n, g, r, trades

def cluster_t(pairs):
    """Mean and t-stat of quarterly averages, because dots bunch together in sell-offs."""
    m = {}
    for d, e in pairs: m.setdefault((d.year, (d.month - 1) // 3), []).append(e)
    q = [st.mean(v) for v in m.values()]
    return st.mean(q) / (st.stdev(q) / math.sqrt(len(q))) if len(q) > 2 and st.stdev(q) else 0

def evidence(res):
    out = []
    def add(label, rows, note=""):
        if len(rows) > 30:
            r = [x[1] for x in rows]; a = [x[2] for x in rows]
            out.append(dict(label=label, n=len(r), win=sum(x > 0 for x in r) / len(r), avg=st.mean(r), norm=st.mean(a),
                            edge=st.mean(r) - st.mean(a), t=cluster_t([(x[0], x[1] - x[2]) for x in rows]), note=note))
    B, S, good, bad, T, base = [], [], [], [], [], []
    past = {(d, c): [] for d in "gr" for c in ("good", "mixed", "poor")}
    for _, b, n, g, r, tr in res:
        f = [b[i+13][4] / b[i+1][1] - 1 for i in range(WARM, n - 13)]
        if len(f) < 50: continue
        mu = st.mean(f); base += f
        drift = math.log(b[n-1][4] / b[WARM][4]) / (n - 1 - WARM)
        for k, i in enumerate(g):
            if i + 13 >= n: continue
            x = (b[i][0], b[i+13][4] / b[i+1][1] - 1, mu); B.append(x)
            p = [t for t in tr[:k] if t["i"] + 13 < i][-3:]     # only results known by then
            if len(p) == 3: (good if all(t["g13"] > 0 for t in p) else bad).append(x)
        for d, sig, ok in (("g", g, lambda x: x > 0), ("r", r, lambda x: x < 0)):     # grade using only what was known then
            for i in sig:
                if i + 13 >= n: continue
                p = [after(b, k) for k in sig if k + 13 < i]; c = grade(sum(map(ok, p)), len(p))
                if c != "few": past[d, c].append((b[i][0], after(b, i), mu))
        S += [(b[i][0], b[i+13][4] / b[i+1][1] - 1, mu) for i in r if i + 13 < n]
        T += [(b[t["i"]][0], math.log1p(t["gain"]), drift * t["weeks"]) for t in tr if t["gain"] is not None and t["weeks"] >= 1]
    add("Green dot, next 13 weeks", B); add("Red dot, next 13 weeks", S)
    add("Green dot when that ticker's last 3 all won", good); add("Green dot when they did not all win", bad)
    for d, w in (("g", "Green"), ("r", "Red")):
        for c in ("good", "mixed", "poor"): add(f"{w} dot when its past record was {c}", past[d, c])
    add("Buy green dot, sell at red dot (log return, open trades included)", T)
    return out, (sum(x > 0 for x in base) / len(base) if base else None)

def changes(rows, day):
    """Compare signals with the last update from an earlier trading day; save today's for next time."""
    f = HERE / "state.json"; old = [json.loads(f.read_text())] if f.exists() else []
    s = max((x for x in old if x["day"] <= day), key=lambda x: (x["day"], bool(x.get("prev"))), default=None)
    prev = None if s is None else s.get("prev") if s["day"] == day else dict(day=s["day"], sig=s["sig"])
    now = {r["sym"]: r["sig"] for r in rows}
    (HERE / "state.json").write_text(json.dumps(dict(day=day, sig=now, prev=prev)))
    if not prev: return dict(day=day, since=None, moved=[])
    return dict(day=day, since=prev["day"], moved=[[k, prev["sig"][k], v] for k, v in now.items()
                if k in prev["sig"] and prev["sig"][k] != v and {"BUY", "SELL"} & {v, prev["sig"][k]}])

def main():
    names = {r["symbol"]: r["name"] for r in csv.DictReader(open(HERE / "tickers.csv"))}
    syms = [s.upper() for s in sys.argv[1:]] or list(names)
    def one(s):
        try: return analyse(s, names.get(s, ""))
        except Exception as e: return s, str(e) or type(e).__name__
    with ThreadPoolExecutor(8) as ex: got = list(ex.map(one, syms))
    res = [x for x in got if len(x) > 2]; bad = [x for x in got if len(x) == 2]
    rows = [x[0] for x in res]; rank = dict(BUY=0, SELL=1, WATCH=2, IGNORE=3)
    rows.sort(key=lambda r: (rank[r["sig"]], r["wave"] if r["sig"] != "SELL" else -r["wave"]))
    tg = targets([r["sym"] for r in rows], {r["sym"]: r["price"] for r in rows})
    for r in rows: r["_c"]["t"] = tg.get(r["sym"])
    (HERE / "report_charts.js").write_text("window.CHARTS=" + json.dumps({r["sym"]: r.pop("_c") for r in rows}, separators=(",", ":")) + ";")
    ev, base = evidence(res)
    with ProcessPoolExecutor(min(6, os.cpu_count() or 2)) as ex:
        jobs = list(ex.map(job, [(r["sym"], r["name"]) for r in rows], chunksize=8))
    tim = [j[0] for j in jobs if j[0]]; fine = [j[1] for j in jobs if j[1]]
    days = sorted(intraday("SPY", "15m", 59))                  # full trading days only
    with ProcessPoolExecutor(min(6, os.cpu_count() or 2)) as ex:
        packed = list(ex.map(pack, [(r["sym"], days) for r in rows], chunksize=4))
    (HERE / "report_times.js").write_text("window.TIMES=" + json.dumps(dict(days=days, data={s: d for s, d, _ in packed if d})) + ";")
    for s, d, e in packed:
        if not d: print("no 5-minute data:", s, e)
    for j in jobs:
        if j[2]: print("no intraday data:", j[2])
    srows = sorted((x[0] for x in tim), key=lambda r: -r["t"]); ssum = summary(tim, fine) if tim else None
    spy = next(x[1] for x in tim if x[0]["sym"] == "SPY") if any(x[0]["sym"] == "SPY" for x in tim) else None
    if spy:                                                    # daily closes, for the Watching tab
        close = lambda e: dict(zip(e["ks"], (p[-1] for p in e["P"])))
        cl = {x[0]["sym"]: close(x[1]) for x in tim}
        (HERE / "report_daily.js").write_text("window.DAILY=" + json.dumps(dict(days=spy["ks"], c={s: [c.get(d) for d in spy["ks"]] for s, c in cl.items()}), separators=(",", ":")) + ";")
    data = dict(chg=changes(rows, days[-1]), srows=srows, ssum=ssum, rows=rows, ev=ev, base=base, skipped=bad, at=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    page = (HERE / "report_template.html").read_text()
    (HERE / "report.html").write_text(page.replace("/*DATA*/null", json.dumps(data).replace("<", "\\u003c")))
    with open(HERE / "report.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["ticker", "name", "signal", "reason", "price", "wave", "rsi", "weeks_since_last_dot", "green_record", "green_rose", "green_dots", "red_record", "red_fell", "red_dots", "last_done_green", "last_done_red", "last_done_gain", "last_done_weeks"] +
            [f"dot{k}_{c}" for k in (1, 2, 3) for c in ("week", "gain", "status", "weeks_held", "gain_13w", "weeks_since_previous_dot")])
        for r in rows:
            l = [r["sym"], r["name"], r["sig"], r["why"], round(r["price"], 4), r["wave"], r["rsi"], r["since"]]
            for k in "gr": q = r["rec"][k]; l += [q["c"], q["w"], q["n"]]
            z = r["done"]; l += [z["date"], z["red"], round(z["gain"], 4), z["weeks"]] if z else [""] * 4
            for t in r["dots"]:
                p = lambda v: "" if v is None else round(v, 4)
                l += [t["date"], p(t["gain"]), "open" if t["open"] else "sold at red dot", t["weeks"], p(t["g13"]), t["gap"]]
            w.writerow(l)
    for s in ("BUY", "SELL", "WATCH"):
        z = [r["sym"] for r in rows if r["sig"] == s]; print(f"{s:6} {len(z):3}  {' '.join(z)}")
    print(f"IGNORE {sum(r['sig'] == 'IGNORE' for r in rows):3}\n")
    for e in ev: print(f"{e['label']:46} n={e['n']:6} win {e['win']:.1%} avg {e['avg']:+.1%} normal {e['norm']:+.1%} edge {e['edge']:+.1%} t={e['t']:.2f}")
    for e in (ssum or {"ev": []})["ev"]: print(f"{e['label']:52} n={e['n']:6} win {e['win']:.1%} avg {e['avg']:+.3%} normal {(e['norm'] or 0):+.3%} after costs {e['net']:+.3%} t={e['t']:.2f}")
    if ssum: print({k: v for k, v in ssum.items() if k != "ev"})
    if base: print(f"any week, next 13 weeks: win {base:.1%}")
    if bad: print("skipped:", "; ".join(f"{s} ({m})" for s, m in bad))
    print("\nWrote report.html and report.csv")

if __name__ == "__main__": main()
