"""Indeksene som kan velges ved siden av landene på nettsiden, og hvilke selskaper som er med i hver.

  S&P 500     samme liste som screeneren bruker (universe.sp500).
  Nasdaq-100, Dow Jones, S&P 400 og S&P/TSX 60
              leses fra tabellene på Wikipedia hver lørdag. Flyttes en tabell ut av artikkelen til en egen listeside
              («List of ... companies»), slik tabellene for Dow Jones og Nasdaq-100 ble i 2026, følges lenken dit, og
              kjøringen sier fra.
              Feiler hentingen, eller har tabellen et antall selskaper som ikke stemmer med indeksen, brukes medlemmene
              fra forrige gjennomgang.
  OBX         står fast her, fordi Euronext bare gir ut hele listen til betalende kunder. Indeksen endres ved revisjonene
              i mars og september, og Euronext melder endringene i en pressemelding («Euronext announces ... results
              OBX® family»). Listen må da oppdateres for hånd. Kjøringen skriver en påminnelse når neste revisjon har vært.

Kjøringen skriver ut hvor mange av selskapene i hver indeks som er med i screeneren, og hvilke som mangler.
Banker og forsikringsselskaper mangler med vilje. Står det andre der, bør listene (usa.csv, kanada.csv) oppdateres.

Tabellen for S&P 400 har også sektor og bransje fra GICS, samme inndeling som S&P 500 har. De brukes for selskapene i usa.csv
som er med i S&P 400, i stedet for Yahoos inndeling. Da regnes f.eks. betalingsselskaper som finans, slik Visa og PayPal gjør.
"""
import re, sys, urllib.parse
from datetime import date
from html.parser import HTMLParser
from .http import hent

SP500, OBX, TSX = "S&P 500", "OBX", "S&P/TSX 60"
WIKIPEDIA = "https://en.wikipedia.org/wiki/"
HODER = {"User-Agent": "aksjeverdi-screener"}   # ikke SEC_USER_AGENT, som inneholder navn og e-post

# Navnet på nettsiden: (sidene på Wikipedia som prøves i rekkefølge, hvor mange selskaper tabellen skal ha, fra og med,
# til og med). Nasdaq-100 og S&P 400 har noen selskaper med to aksjeklasser (f.eks. GOOGL og GOOG), så de har litt flere rader.
WIKI = {
    "Nasdaq-100": (("List_of_NASDAQ-100_companies", "Nasdaq-100"), 95, 110),
    "Dow Jones": (("List_of_Dow_Jones_Industrial_Average_companies", "Dow_Jones_Industrial_Average"), 30, 30),
    "S&P 400": (("List_of_S%26P_400_companies",), 380, 420),
    TSX: (("S%26P/TSX_60",), 55, 65),
}
MAKS_SIDER = 4   # per indeks, med listesidene det lenkes til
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
    """Alle tabellene på en side: {"id", "klasse", "rader": [[[celletype, tekst, rowspan, colspan], ...], ...]}.
    Fotnoter ([1]) tas ikke med."""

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
            tall = lambda n: int(re.sub(r"\D", "", a.get(n) or "") or 1)
            self._celle = [tag, "", tall("rowspan"), tall("colspan")]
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


def _rutenett(rader):
    """Radene med celler som strekker seg over flere rader eller kolonner (rowspan, colspan) gjentatt, så kolonnene står likt."""
    ut, videre = [], {}   # kolonne -> [rader igjen, celle]
    for rad in rader:
        ny, i, celler = [], 0, iter(rad)
        while True:
            if i in videre:
                igjen, celle = videre[i]
                ny.append(celle)
                videre[i][0] -= 1
                if videre[i][0] == 0:
                    del videre[i]
                i += 1
                continue
            celle = next(celler, None)
            if celle is None:
                break
            for _ in range(celle[3]):
                if celle[2] > 1:
                    videre[i] = [celle[2] - 1, celle]
                ny.append(celle)
                i += 1
        ut.append(ny)
    return ut


def _tekst(celle):
    return " ".join(celle[1].split())


def tabell(side_html, fra, til):
    """[(ticker, navn, GICS-sektor, GICS-bransje)] fra den første tabellen med en kolonne for ticker og et antall rader som
    passer med indeksen. Sektor og bransje er "" når tabellen ikke har dem. Tabellen med id «constituents» prøves først,
    så de andre tabellene med klassen «wikitable» (Wikipedias vanlige tabeller), og til sist resten.
    Endringstabellene på de samme sidene har også tickere, men flere rader."""
    p = _Tabeller()
    p.feed(side_html)
    vanlig = lambda t: "wikitable" in t["klasse"].split()
    sett = []
    for t in sorted((t for t in p.tabeller if t["rader"]), key=lambda t: (t["id"] != "constituents", not vanlig(t))):
        rader = _rutenett(t["rader"])
        hode = [_tekst(c) for c in rader[0]]
        kol = next((i for i, h in enumerate(hode) if h in ("Symbol", "Ticker", "Ticker symbol")), None)
        navn = next((i for i, h in enumerate(hode) if h in ("Company", "Security", "Name")), None)
        sektor, bransje = (next((i for i, h in enumerate(hode) if h == n), None) for n in ("GICS Sector", "GICS Sub-Industry"))
        felt = lambda rad, i: _tekst(rad[i]) if i is not None and len(rad) > i else ""
        ut = []
        for rad in rader[1:] if kol is not None else []:
            if len(rad) <= kol or not any(c[0] == "td" for c in rad):
                continue
            ticker = _tekst(rad[kol]).split(":")[-1].replace(" ", "").upper()   # «NYSE: MMM» -> MMM
            if TICKER.match(ticker):
                ut.append((ticker, felt(rad, navn), felt(rad, sektor), felt(rad, bransje)))
        if fra <= len(ut) <= til:
            return ut
        if vanlig(t) or kol is not None or len(rader) > 20:   # ikke menyer og faktabokser
            sett.append(f"{t['id'] or '-'}{'' if vanlig(t) else ' (' + (t['klasse'] or 'uten klasse')[:40] + ')'}: "
                        f"{'|'.join(hode)[:80]}, {len(rader) - 1} rader" + (f", {len(ut)} tickere" if kol is not None else ""))
    raise ValueError(f"fant ingen tabell med {fra}–{til} selskaper blant {len(p.tabeller)} tabeller ({'; '.join(sett[:8])})")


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
    for ticker, selskap, *_ in liste:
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


def listelenker(side_html, side):
    """Lenkene på en side til andre sider om det samme som kan ha tabellen («List of Dow Jones Industrial Average companies»
    fra «Dow_Jones_Industrial_Average»), de som handler om selskapene først. Wikipedia lenker dit når en tabell flyttes ut.
    Sider om tidligere sammensetninger («Historical components ...») tas ikke med."""
    enkel = lambda t: re.sub(r"[_\-]", " ", urllib.parse.unquote(t).lower())
    om_selskapene = lambda t: re.search(r"compan|component|constituent", t)
    ut = []
    for lenke in re.findall(r'href="(?:(?:https?:)?//en\.wikipedia\.org)?(?:/wiki/|\./)([^"#?:]+)[^"]*"', side_html):
        e = enkel(lenke)
        if (enkel(side) in e and e != enkel(side) and (e.startswith("list of") or om_selskapene(e))
                and not re.search(r"histor|former", e) and lenke not in ut):
            ut.append(lenke)
    return sorted(ut, key=lambda l: not om_selskapene(enkel(l)))


def fra_wikipedia(sider, fra, til):
    """(tabellen, siden den sto på) fra den første siden som har den, og ellers fra listesidene det lenkes til."""
    kø, prøvd, feil = list(sider), [], []
    while kø and len(prøvd) < MAKS_SIDER:
        side = kø.pop(0)
        if side in prøvd:
            continue
        prøvd.append(side)
        try:
            side_html = hent(WIKIPEDIA + side, HODER, forsok=3, timeout=30).decode("utf-8")
        except Exception as e:
            feil.append(f"{side}: {e}")
            continue
        try:
            return tabell(side_html, fra, til), side
        except ValueError as e:
            feil.append(f"{side}: {e}")
            kø += listelenker(side_html, side)
    raise ValueError("; ".join(feil))


def hent_tabeller():
    """{indeks: [(ticker, navn, sektor, bransje)]} fra Wikipedia, None for indekser som ikke kunne hentes."""
    ut = {}
    for indeks, (sider, fra, til) in WIKI.items():
        try:
            ut[indeks], side = fra_wikipedia(sider, fra, til)
            if side != sider[0]:
                print(f"{indeks}: tabellen står nå på {WIKIPEDIA}{side}. Oppdater WIKI i indekser.py.", file=sys.stderr)
        except Exception as e:
            ut[indeks] = None
            print(f"Fikk ikke {indeks} fra Wikipedia ({e})", file=sys.stderr)
    return ut


def gics(selskaper, tabeller):
    """Gir selskapene i S&P 400 sektor og bransje fra GICS (tabellen på Wikipedia), samme inndeling som i S&P 500."""
    per = {_norm(t): (sektor, bransje) for t, _, sektor, bransje in tabeller.get("S&P 400") or [] if sektor}
    for s in selskaper:
        sektor, bransje = per.get(_norm(s["ticker"]), (None, None))
        if sektor:
            s["sektor"], s["bransje"] = sektor, bransje or s.get("bransje")


def medlemmer(selskaper, sp500, kanadiske=(), forrige=None, tabeller=None, i_dag=None):
    """{indeks: tickere i screeneren} i rekkefølgen på nettsiden, bare indekser med selskaper.
    `selskaper` er hele utvalget, også selskapene som hoppes over. `kanadiske` er tickerne til kanadiske selskaper.
    `tabeller` er fra hent_tabeller(). Mangler en indeks der, brukes medlemmene fra forrige gjennomgang."""
    tabeller = hent_tabeller() if tabeller is None else tabeller
    ut = {SP500: {s["ticker"] for s in sp500}, OBX: set(OBX_LISTE)}
    for indeks in WIKI:
        liste = tabeller.get(indeks)
        if liste is None:
            ut[indeks] = _fra_forrige(forrige, indeks)
            print(f"{indeks}: bruker {len(ut[indeks])} selskaper fra forrige gjennomgang", file=sys.stderr)
            continue
        ut[indeks], mangler = finn(indeks, liste, selskaper, set(kanadiske))
        print(f"{indeks}: {len(liste)} selskaper på Wikipedia, {len(ut[indeks])} i screeneren"
              + (f". Ikke med: {', '.join(mangler)}" if mangler else ""), file=sys.stderr)
    if (i_dag or date.today()).isoformat() >= OBX_NESTE:
        print(f"OBX har trolig endret seg ved revisjonen før {OBX_NESTE}. Oppdater OBX_LISTE i indekser.py.", file=sys.stderr)
    return {n: ut[n] for n in REKKEFØLGE if ut.get(n)}
