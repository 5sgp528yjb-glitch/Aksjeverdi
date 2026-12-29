"""Indeksene som kan velges ved siden av landene på nettsiden, og hvilke selskaper som er med i hver.

  S&P 500     samme liste som screeneren bruker (universe.sp500).
  Nasdaq-100, Dow Jones, S&P 400 og S&P/TSX 60
              leses fra tabellene på Wikipedia hver lørdag. Feiler hentingen, eller har tabellen et antall selskaper
              som ikke stemmer med indeksen, brukes medlemmene fra forrige gjennomgang.
  OBX         står fast her, fordi Euronext bare gir ut hele listen til betalende kunder. Indeksen endres ved revisjonene
              i mars og september, og Euronext melder endringene i en pressemelding («Euronext announces ... results
              OBX® family»). Listen må da oppdateres for hånd. Kjøringen skriver en påminnelse når neste revisjon har vært.

Kjøringen skriver ut hvor mange av selskapene i hver indeks som er med i screeneren, og hvilke som mangler.
Banker og forsikringsselskaper mangler med vilje. Står det andre der, bør listene (usa.csv, kanada.csv) oppdateres.
"""
import re, sys
from datetime import date
from html.parser import HTMLParser
from .http import hent

SP500, OBX, TSX = "S&P 500", "OBX", "S&P/TSX 60"
WIKIPEDIA = "https://en.wikipedia.org/wiki/"
HODER = {"User-Agent": "aksjeverdi-screener"}   # ikke SEC_USER_AGENT, som inneholder navn og e-post

# Navnet på nettsiden: (siden på Wikipedia, hvor mange selskaper tabellen skal ha, fra og med, til og med).
# Nasdaq-100 og S&P 400 har noen selskaper med to aksjeklasser (f.eks. GOOGL og GOOG), så de har litt flere rader.
WIKI = {
    "Nasdaq-100": ("Nasdaq-100", 95, 110),
    "Dow Jones": ("Dow_Jones_Industrial_Average", 30, 30),
    "S&P 400": ("List_of_S%26P_400_companies", 380, 420),
    TSX: ("S%26P/TSX_60", 55, 65),
}
REKKEFØLGE = [SP500, "Nasdaq-100", "Dow Jones", "S&P 400", TSX, OBX]

# OBX etter revisjonen i september 2026, gjeldende fra 21. september 2026 (Euronexts liste per 30.09.2026 og pressemeldingen
# om revisjonen). Tickerne er screenerens: .OL for selskapene i norge.csv, ellers tickeren i USA (europa.csv).
OBX_NESTE = "2027-03-22"   # dagen etter at neste revisjon trer i kraft
OBX_LISTE = {"AKER.OL", "AKRBP.OL", "BNOR.OL", "BWLP", "DNB.OL", "EQNR", "FRO", "GJF.OL", "HAUTO.OL", "KMAR.OL", "KOG.OL",
             "MOWI.OL", "NAS.OL", "NHY.OL", "NOD.OL", "ORK.OL", "SALM.OL", "STB.OL", "SUBC.OL", "TEL.OL", "TGS.OL", "TOM.OL",
             "VAR.OL", "VEND.OL", "YAR.OL"}

# Ticker på Toronto-børsen -> ticker i USA, der de er ulike. Andre kanadiske selskaper finnes på samme ticker eller navn.
TSX_USA = {"CNR": "CNI", "T": "TU", "ABX": "B", "K": "KGC", "GIB.A": "GIB", "MG": "MGA", "CCO": "CCJ", "PPL": "PBA",
           "TECK.B": "TECK", "RCI.B": "RCI"}
TICKER = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,9}$")
SELSKAPSORD = {"inc", "incorporated", "corp", "corporation", "co", "company", "ltd", "limited", "plc", "the", "sa", "nv", "se", "ag"}


class _Tabeller(HTMLParser):
    """Alle tabellene på en side: {"id", "klasse", "rader": [[(celletype, tekst), ...], ...]}. Fotnoter ([1]) tas ikke med."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tabeller, self._åpne, self._celle, self._fotnote = [], [], None, 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "table":
            self._åpne.append({"id": a.get("id") or "", "klasse": a.get("class") or "", "rader": []})
            self.tabeller.append(self._åpne[-1])
        elif not self._åpne:
            return
        elif tag == "tr":
            self._åpne[-1]["rader"].append([])
        elif tag in ("td", "th") and self._åpne[-1]["rader"]:
            self._celle = [tag, ""]
            self._åpne[-1]["rader"][-1].append(self._celle)
        elif tag == "sup":
            self._fotnote += 1
        elif tag == "br" and self._celle:
            self._celle[1] += " "

    def handle_endtag(self, tag):
        if tag == "table" and self._åpne:
            self._åpne.pop()
            self._celle = None
        elif tag in ("td", "th"):
            self._celle = None
        elif tag == "sup":
            self._fotnote = max(0, self._fotnote - 1)

    def handle_data(self, tekst):
        if self._celle is not None and not self._fotnote:
            self._celle[1] += tekst


def _tekst(celle):
    return " ".join(celle[1].split())


def tabell(side_html, fra, til):
    """[(ticker, navn)] fra den første tabellen med en kolonne for ticker og et antall rader som passer med indeksen.
    Tabellen med id «constituents» prøves først. Endringstabellene på de samme sidene har også tickere, men flere rader."""
    p = _Tabeller()
    p.feed(side_html)
    for t in sorted(p.tabeller, key=lambda t: t["id"] != "constituents"):
        if "wikitable" not in t["klasse"].split() or not t["rader"]:
            continue
        hode = [_tekst(c) for c in t["rader"][0]]
        kol = next((i for i, h in enumerate(hode) if h in ("Symbol", "Ticker", "Ticker symbol")), None)
        navn = next((i for i, h in enumerate(hode) if h in ("Company", "Security", "Name")), None)
        if kol is None:
            continue
        ut = []
        for rad in t["rader"][1:]:
            if len(rad) <= kol or not any(c[0] == "td" for c in rad):
                continue
            ticker = _tekst(rad[kol]).split(":")[-1].replace(" ", "").upper()   # «NYSE: MMM» -> MMM
            if TICKER.match(ticker):
                ut.append((ticker, _tekst(rad[navn]) if navn is not None and len(rad) > navn else ""))
        if fra <= len(ut) <= til:
            return ut
    raise ValueError(f"fant ingen tabell med {fra}–{til} selskaper")


def _norm(ticker):
    """BRK.B, BRK-B og BRK/B er samme aksje."""
    return re.sub(r"[./]", "-", ticker.upper())


def _navn(navn):
    ord_ = re.sub(r"[^a-z0-9 ]", " ", navn.lower().replace("&", " and ")).split()
    return " ".join(o for o in ord_ if o not in SELSKAPSORD)


def _fra_forrige(forrige, indeks):
    return {r["ticker"] for r in (forrige or {}).get("selskaper", []) if indeks in (r.get("indekser") or [])}


def finn(indeks, liste, selskaper, kanadiske):
    """Tickerne i screeneren for selskapene i en indeks, og tickerne fra indeksen som ikke ble funnet.
    Toronto-børsen har noen av de samme tickerne som amerikanske selskaper (T er Telus der og AT&T i USA), så S&P/TSX 60
    søkes bare blant kanadiske selskaper, med tickeren i USA der den er en annen, ellers med navnet."""
    per = {_norm(s["ticker"]): s["ticker"] for s in selskaper}
    navn = {_navn(s["navn"]): s["ticker"] for s in selskaper}
    funnet, mangler = set(), []
    for ticker, selskap in liste:
        if indeks != TSX:
            treff = per.get(_norm(ticker))
        elif ticker in TSX_USA:
            treff = per.get(_norm(TSX_USA[ticker]))
        else:
            treff = per.get(_norm(ticker))
            if treff not in kanadiske:   # f.eks. Waste Connections, som har hovedkontor i USA, men er med i S&P/TSX 60
                treff = navn.get(_navn(selskap)) if selskap else None
        if treff:
            funnet.add(treff)
        else:
            mangler.append(ticker)
    return funnet, mangler


def medlemmer(selskaper, sp500, kanadiske=(), forrige=None, i_dag=None):
    """{indeks: tickere i screeneren} i rekkefølgen på nettsiden, bare indekser med selskaper.
    `selskaper` er hele utvalget, også selskapene som hoppes over. `kanadiske` er tickerne til kanadiske selskaper."""
    ut = {SP500: {s["ticker"] for s in sp500}, OBX: set(OBX_LISTE)}
    for indeks, (side, fra, til) in WIKI.items():
        try:
            liste = tabell(hent(WIKIPEDIA + side, HODER, forsok=3, timeout=30).decode("utf-8"), fra, til)
        except Exception as e:
            ut[indeks] = _fra_forrige(forrige, indeks)
            print(f"Fikk ikke {indeks} fra Wikipedia ({e}), bruker {len(ut[indeks])} selskaper fra forrige gjennomgang", file=sys.stderr)
            continue
        ut[indeks], mangler = finn(indeks, liste, selskaper, set(kanadiske))
        print(f"{indeks}: {len(liste)} selskaper på Wikipedia, {len(ut[indeks])} i screeneren"
              + (f". Ikke med: {', '.join(mangler)}" if mangler else ""), file=sys.stderr)
    if (i_dag or date.today()).isoformat() >= OBX_NESTE:
        print(f"OBX har trolig endret seg ved revisjonen før {OBX_NESTE}. Oppdater OBX_LISTE i indekser.py.", file=sys.stderr)
    return {n: ut[n] for n in REKKEFØLGE if ut.get(n)}
