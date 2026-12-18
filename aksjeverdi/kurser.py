"""Siste aksjekurs. Henter alle på én gang via yfinance, med Nasdaq som reserve per ticker."""
import json, sys
from .http import hent

NETTLESER = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
                           "Chrome/131 Safari/537.36", "Accept": "application/json"}


def _yahoo_navn(ticker):
    return ticker.replace(".", "-")


def _yfinance(tickers):
    import yfinance as yf
    navn = [_yahoo_navn(t) for t in tickers]
    df = yf.download(navn, period="5d", interval="1d", auto_adjust=False, progress=False,
                     threads=True, group_by="column")
    luk = df["Close"]
    ut = {}
    for t, n in zip(tickers, navn):
        try:
            serie = luk[n] if hasattr(luk, "columns") else luk
            serie = serie.dropna()
            if len(serie):
                ut[t] = float(serie.iloc[-1])
        except KeyError:
            pass
    return ut


def _nasdaq(ticker):
    url = f"https://api.nasdaq.com/api/quote/{ticker.replace('.', '/')}/info?assetclass=stocks"
    data = json.loads(hent(url, NETTLESER, forsok=2, timeout=20))
    pris = data["data"]["primaryData"]["lastSalePrice"]
    return float(pris.replace("$", "").replace(",", ""))


def kurser(tickers):
    """{ticker: siste kurs} for alle tickere det fantes kurs for."""
    ut = {}
    try:
        ut = _yfinance(tickers)
    except Exception as e:
        print(f"yfinance feilet: {e}", file=sys.stderr)
    for t in tickers:
        if t not in ut:
            try:
                ut[t] = _nasdaq(t)
            except Exception as e:
                print(f"  kurs {t} via Nasdaq: {e}", file=sys.stderr)
    return {t: k for t, k in ut.items() if k and k > 0}
