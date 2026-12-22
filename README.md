# Green-dot screener

A mechanical stock screen using the WaveTrend indicator, plus time-of-day tests. Rebuilt after each US trading day.
Prices come from Yahoo Finance's unofficial feed. This is not financial advice.

- `screener.py` builds the report. `tickers.csv` is the list it scans.
- `top10.py` prints the most profitable same-day buy and sell times.
- `low_finder.pine` is the TradingView version of the indicator.

WaveTrend formula by LazyBear; layout modelled on the open-source VuManChu Cipher B + Divergences.
