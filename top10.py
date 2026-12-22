#!/usr/bin/env python3
"""Ten most profitable same-day buy/sell times across all tickers. Run screener.py first."""
import array, base64, json, pathlib, re, statistics as st
H = pathlib.Path(__file__).resolve().parent
D = json.loads(re.search(r"const D=(.*?),\$=i=>", (H / "report.html").read_text(), re.S).group(1))
name = {r["sym"]: r["name"] for r in D["rows"]}
US = ["14:30","15:30","16:30","17:30","18:30","19:30","20:30","21:00"]; UK = [f"{i:02d}:00" for i in range(25)]
p = lambda v: f"{v:+.2%}"

def show(title, x, test=True):   # x: (avg, sym, buy, sell, win, first half, second half, days, median)
    print(f"\n{title}: {len(x):,} combinations")
    for a in sorted(x, reverse=True)[:10]:
        print(f"{a[1]:8} {name[a[1]][:24]:24} buy {a[2]} sell {a[3]}  avg {p(a[0])}  after costs {p(a[0]-.001)}  up {a[4]:.0%}  median {p(a[8]) if a[8] is not None else '-'}  halves {p(a[5])} {p(a[6])}  days {a[7]}")
    if not test: return   # best pairs were chosen using both halves, so a halves test would flatter them
    t = sorted(x, key=lambda a: -a[5])[:10]
    print("  test: top 10 by first half averaged", p(st.mean(a[5] for a in t)), "then", p(st.mean(a[6] for a in t)), "in the second half;",
          sum(a[6] > .001 for a in t), "of 10 still beat costs")
    t = sorted(x, key=lambda a: -a[5])[:100]
    print("  test: top 100", p(st.mean(a[5] for a in t)), "then", p(st.mean(a[6] for a in t)), ";", sum(a[6] > .001 for a in t), "of 100 beat costs")

L = []
for r in D["srows"]:
    T = UK if r["sym"].endswith("-USD") else US; c = json.loads((H / "cache" / f"{r['sym']}.60m.json").read_text()); P = [c[k] for k in sorted(c)]; k = 0
    for a in range(len(T) - 1):
        for b in range(a + 1, len(T)):
            g = r["grid"][k]; k += 1
            L.append((g[0], r["sym"], T[a], T[b], g[1], g[2], g[3], r["days"], st.median(q[b] / q[a] - 1 for q in P) if g[0] > .0012 else None))
show("Almost 3 years, hourly", L)

j = json.loads((H / "report_times.js").read_text()[len("window.TIMES="):-1]); n = len(j["days"]); S = []
lab = lambda i: f"{(540+i*5)//60:02d}:{(540+i*5)%60:02d}"
for s, d in j["data"].items():
    v = array.array("h"); v.frombytes(base64.b64decode(d)); ix = range(66, 145, 3)
    C = {i: [None if v[k*157+i] == -32768 else 1 + v[k*157+i] / 1e4 for k in range(n)] for i in ix}
    for a in ix:
        for b in range(a + 3, 145, 3):
            g = [(k, y / x - 1) for k, (x, y) in enumerate(zip(C[a], C[b])) if x and y]
            if len(g) < 40: continue
            r = [q for _, q in g]; f = [q for k, q in g if k < n // 2]; l = [q for k, q in g if k >= n // 2]
            if len(f) > 9 and len(l) > 9: S.append((sum(r) / len(r), s, lab(a), lab(b), sum(q > 0 for q in r) / len(r), sum(f)/len(f), sum(l)/len(l), len(r), st.median(r)))
show(f"Last {n} days, every 15 minutes, US market hours", S)
best = {}
for a in S:
    if a[1] not in best or a > best[a[1]]: best[a[1]] = a
show("Same, best pair per ticker", list(best.values()), False)
bl = {}
for a in L:
    if a[1] not in bl or a > bl[a[1]]: bl[a[1]] = a
show("3 years, best pair per ticker", list(bl.values()), False)
