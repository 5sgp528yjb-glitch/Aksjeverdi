"""Siste aksjekurs. Henter alle på én gang via yfinance, med Nasdaq som reserve per ticker."""
import json, re, sys
from .http import hent

NETTLESER = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
                           "Chrome/131 Safari/537.36", "Accept": "application/json"}


def _yahoo_navn(ticker):
    """BRK.B heter BRK-B hos Yahoo, men børskoden i UMI.BR og FUR.AS skal stå."""
    return re.sub(r"\.([A-Z])$", r"-\1", ticker)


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


def kurser(tickers, splitter=None):
    """{ticker: siste kurs} for alle tickere det fantes kurs for.
    Gis en tom dict som `splitter`, fylles den med {ticker: [(dato, forhold)]} for splitter siste måned."""
    ut = {}
    for t in tickers:
        try:
            ut[t], spl = yahoo_chart(t, "1mo", "1d")
            if splitter is not None and spl:
                splitter[t] = spl
        except Exception as e:
            print(f"  kurs {t} via Yahoo chart: {e}", file=sys.stderr)
    mangler = [t for t in tickers if not ut.get(t)]
    try:
        if mangler:
            ut.update(_yfinance(mangler))
    except Exception as e:
        print(f"yfinance feilet: {e}", file=sys.stderr)
    for t in tickers:
        if not ut.get(t):
            try:
                ut[t] = _nasdaq(t)
            except Exception as e:
                print(f"  kurs {t} via Nasdaq: {e}", file=sys.stderr)
    return {t: k for t, k in ut.items() if k and k > 0}



def yahoo_chart(ticker, rekkevidde="10y", intervall="1wk", med_historikk=False):
    """Kurs og aksjesplitter fra Yahoos chart-API (samme kilde som backtesten)."""
    from datetime import datetime, timezone
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{_yahoo_navn(ticker)}"
           f"?range={rekkevidde}&interval={intervall}&events=split")
    r = json.loads(hent(url, {"User-Agent": "aksjeverdi-screener"}, forsok=4, timeout=30))["chart"]["result"][0]
    spl = r.get("events", {}).get("splits", {})
    splitter = sorted((datetime.fromtimestamp(int(k), timezone.utc).date(), v["numerator"] / v["denominator"])
                      for k, v in spl.items())
    if med_historikk:
        ts = r.get("timestamp") or []
        luk = (r.get("indicators", {}).get("quote") or [{}])[0].get("close") or []
        maaned = {}
        for t, c in zip(ts, luk):
            if c:
                maaned[datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m")] = round(c, 2)
        return r["meta"].get("regularMarketPrice"), splitter, sorted(maaned.items())
    return r["meta"].get("regularMarketPrice"), splitter
