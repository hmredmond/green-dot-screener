"""Fail if the report is missing much of its data, so a bad run never replaces a good page."""
import datetime as dt, json, pathlib, re, sys
D = json.loads(re.search(r"const D=(.*?),\$=i=>", pathlib.Path("report.html").read_text(), re.S).group(1))
T = json.loads(pathlib.Path("report_times.js").read_text()[len("window.TIMES="):-1])
age = (dt.date.today() - dt.date.fromisoformat(T["days"][-1])).days
n = dict(weekly=len(D["rows"]), hourly=len(D["srows"]), five_minute=len(T["data"]), days=len(T["days"]), newest_day_age=age)
print(n)
if min(n["weekly"], n["hourly"], n["five_minute"]) < 450 or n["days"] < 40 or age > 6: sys.exit("Data incomplete: keeping the previous page")
