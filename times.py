"""5-minute prices, 09:00 to 22:00 UK time, last ~60 days, packed small for the report's time checker."""
import array, base64, datetime as dt, gzip, json, pathlib, time, urllib.request
from zoneinfo import ZoneInfo

HERE = pathlib.Path(__file__).resolve().parent
NY, UK = ZoneInfo("America/New_York"), ZoneInfo("Europe/London")
START, SLOTS, NONE = 540, 157, -32768        # minutes after midnight UK; 5-minute slots; no trade
CLOSE = (1260 - START) // 5                  # 21:00, the US close

def pack(a):
    """One ticker: for each day, price at each slot as hundredths of a percent from that day's first price."""
    sym, days = a; f = HERE / "cache" / f"{sym}.5m.json"
    if f.exists() and time.time() - f.stat().st_mtime < 20 * 3600:
        j = json.loads(f.read_text())
        if j["days"] == days: return sym, j["data"], ""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=60d&interval=5m&includePrePost=true"
    for k in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Encoding": "gzip"})
            raw = urllib.request.urlopen(req, timeout=40).read()
            r = json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)["chart"]["result"][0]; break
        except Exception as e:
            if k == 2: return sym, None, str(e)
            time.sleep(2 * (k + 1))
    q = r["indicators"]["quote"][0]; coin = sym.endswith("-USD"); z, add = (UK, 0) if coin else (NY, 300)
    ix = {d: i for i, d in enumerate(days)}; P = [[None] * SLOTS for _ in days]; C = [[None] * (SLOTS + 1) for _ in days]
    for t, o, c in zip(r["timestamp"], q["open"], q["close"]):
        if not o or not c: continue
        x = dt.datetime.fromtimestamp(t, z); m = x.hour * 60 + x.minute + add - START; d = ix.get(str(x.date()))
        if d is None or m % 5 or not 0 <= m // 5 < SLOTS: continue
        P[d][m // 5] = o; C[d][m // 5 + 1] = c
    out = array.array("h")
    for p, c in zip(P, C):
        # price at a time = first trade from then, else the last trade in the 5 minutes before
        v = [p[i] or c[i] for i in range(SLOTS)]
        if not coin and c[CLOSE]: v[CLOSE] = c[CLOSE]          # 21:00 is the end of normal trading, not after-hours
        base = next((x for x in v if x), None)
        out.extend(NONE if not x else max(-32000, min(32000, round((x / base - 1) * 1e4))) for x in v)
    data = base64.b64encode(out.tobytes()).decode(); f.write_text(json.dumps(dict(days=days, data=data))); return sym, data, ""

def check(packed, days, sell, buy):
    """Same sum as the report's checker, for the command line. Times are UK 'HH:MM', first leg sells."""
    s = lambda t: round((int(t[:2]) * 60 + int(t[3:]) - START) / 5)
    a, b, g, per = s(sell), s(buy), [], {}
    for sym, d in packed.items():
        v = array.array("h"); v.frombytes(base64.b64decode(d))
        for k in range(len(days)):
            x, y = v[k * SLOTS + a], v[k * SLOTS + b]
            if x != NONE and y != NONE: r = (1 + x / 1e4) / (1 + y / 1e4) - 1; g.append(r); per.setdefault(sym, []).append(r)
    n = len(g)
    return dict(trades=n, gained=round(sum(x > 0 for x in g) / n, 4), same=round(sum(x == 0 for x in g) / n, 4), avg=round(sum(g) / n, 6), after=round(sum(x > .001 for x in g) / n, 4)), per
