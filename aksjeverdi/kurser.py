"""Siste aksjekurs. Prøver Yahoo Finance først, deretter Stooq."""
import csv, io, json, sys, time
from .http import hent

NETTLESER = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}


def _yahoo(ticker):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker.replace('.', '-')}?range=5d&interval=1d"
    data = json.loads(hent(url, NETTLESER, forsok=2, timeout=20))
    meta = data["chart"]["result"][0]["meta"]
    return float(meta["regularMarketPrice"])


def _stooq(ticker):
    url = f"https://stooq.com/q/l/?s={ticker.replace('.', '-').lower()}.us&f=sd2t2ohlcv&h&e=csv"
    rad = next(csv.DictReader(io.StringIO(hent(url, NETTLESER, forsok=2, timeout=20).decode())))
    return float(rad["Close"])


def kurs(ticker):
    for kilde in (_yahoo, _stooq):
        try:
            k = kilde(ticker)
            if k > 0:
                return k
        except Exception as e:  # prøv neste kilde
            print(f"  kurs {ticker} via {kilde.__name__}: {e}", file=sys.stderr)
        time.sleep(0.2)
    return None
