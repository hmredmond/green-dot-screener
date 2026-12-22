"""Analysts' 12-month price targets and ratings from Yahoo Finance (unofficial). The report still works without them."""
import http.cookiejar, json, pathlib, time, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

F = pathlib.Path(__file__).resolve().parent / "cache" / "analysts.json"

def targets(syms, prices):
    if F.exists() and time.time() - F.stat().st_mtime < 20 * 3600: return json.loads(F.read_text())
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    op.addheaders = [("User-Agent", "Mozilla/5.0")]
    try:
        try: op.open("https://fc.yahoo.com", timeout=20)
        except urllib.error.HTTPError: pass                       # this page only sets a cookie
        crumb = op.open("https://query1.finance.yahoo.com/v1/test/getcrumb", timeout=20).read().decode()
    except Exception as e: print("no analyst data:", e); return {}
    def one(s):
        url = f"https://query1.finance.yahoo.com/v10/finance/quoteSummary/{s}?" + urllib.parse.urlencode(
            dict(modules="financialData,recommendationTrend", crumb=crumb))
        for k in range(3):
            try: r = json.load(op.open(url, timeout=20))["quoteSummary"]["result"][0]; break
            except urllib.error.HTTPError as e:
                if e.code == 404 or k == 2: return s, None
                time.sleep(2 * (k + 1))
            except Exception: return s, None
        f = r.get("financialData", {}); v = lambda k: (f.get(k) or {}).get("raw")
        lo, avg, hi, n = v("targetLowPrice"), v("targetMeanPrice"), v("targetHighPrice"), v("numberOfAnalystOpinions")
        # a target far from the price is usually quoted in another currency or from before a share split
        if not (lo and avg and hi and n) or not .2 < avg / prices[s] < 5: return s, None
        t = next((x for x in r.get("recommendationTrend", {}).get("trend", []) if x.get("period") == "0m"), {})
        g = lambda *k: sum(t.get(x) or 0 for x in k)
        return s, dict(l=round(lo, 2), m=round(avg, 2), h=round(hi, 2), n=n, r=[g("strongBuy", "buy"), g("hold"), g("sell", "strongSell")])
    with ThreadPoolExecutor(6) as ex: out = {s: t for s, t in ex.map(one, [s for s in syms if not s.endswith("-USD")]) if t}
    print(f"analyst targets for {len(out)} tickers")
    if out: F.parent.mkdir(exist_ok=True); F.write_text(json.dumps(out))
    return out
