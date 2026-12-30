"""Makroanalysene uten API: Claude skriver dem i en Claude Code-økt (planlagt oppgave hver måned), så de koster ingenting ekstra.

  python -m aksjeverdi.makro liste [--alle]          # kvalitetsaksjene som skal ha ny analyse, billigst først
  python -m aksjeverdi.makro grunnlag DXC MAT        # modellens tall og utdrag av siste kvartalsrapport for hver aksje
  python -m aksjeverdi.makro lagre DXC utkast.txt    # kontrollerer teksten og skriver tekster/DXC.json

Teksten skrives etter reglene i tekster.SYSTEM, i formatet «BESKRIVELSE: … KORT: … MAKRO: …». Aksjesiden viser kortversjonen
og den detaljerte analysen bak knappen «Detaljert makro». Siste kvartalsrapport hentes fra SEC
(børsmeldingen med kvartalstallene, 8-K eller 6-K) og for norske selskaper fra NewsWeb. En aksje skal ha ny analyse når den mangler
eller er eldre enn 20 dager. Knappen «Lag ny analyse» på aksjesiden bruker fortsatt API-et (tekster.py), og bare når noen trykker.
"""
import argparse, html, json, os, re, sys, tempfile, time
from datetime import date, datetime
from . import tekster
from .http import hent

DATA = "https://5sgp528yjb-glitch.github.io/Aksjeverdi/data.json"
BUFFER = os.path.join(tempfile.gettempdir(), "aksjeverdi-makro")
MAKS_ALDER = 20        # dager før en analyse skrives på nytt
UTDRAG = 7000          # tegn fra kvartalsrapporten
SEC = "https://www.sec.gov"


def _buffer(navn, alder, lag):
    """Leser fra hurtigbufferen hvis filen er yngre enn `alder` sekunder, ellers lages den med `lag()`."""
    os.makedirs(BUFFER, exist_ok=True)
    sti = os.path.join(BUFFER, navn)
    if os.path.exists(sti) and time.time() - os.path.getmtime(sti) < alder:
        with open(sti, encoding="utf-8") as f:
            return json.load(f)
    ut = lag()
    with open(sti, "w", encoding="utf-8") as f:
        json.dump(ut, f, ensure_ascii=False)
    return ut


def les_data(kilde=DATA):
    if not kilde.startswith("http"):
        return tekster.les(kilde)
    return _buffer("data.json", 6 * 3600, lambda: tekster.les(kilde))


def kvalitetsaksjer(data):
    """Kvalitetsaksjene med beregnet verdi, billigst mot verdien først (som listen på forsiden)."""
    rader = [r for r in data["selskaper"] if r.get("kvalitet") and r.get("kurs_mot_verdi") is not None]
    return sorted(rader, key=lambda r: r["kurs_mot_verdi"])


def eksisterende(ticker):
    sti = os.path.join(tekster.MAPPE, f"{ticker}.json")
    if not os.path.exists(sti):
        return None
    with open(sti, encoding="utf-8") as f:
        return json.load(f)


def alder(t, idag=None):
    """Dager siden teksten ble skrevet, eller None hvis den mangler."""
    if not t or not t.get("oppdatert"):
        return None
    return ((idag or date.today()) - datetime.strptime(t["oppdatert"], "%d.%m.%Y").date()).days


def skal_skrives(data, maks_alder=MAKS_ALDER, idag=None):
    """Kvalitetsaksjene uten analyse eller med analyse eldre enn `maks_alder` dager, billigst først."""
    ut = []
    for r in kvalitetsaksjer(data):
        a = alder(eksisterende(r["ticker"]), idag)
        if a is None or a > maks_alder:
            ut.append(r)
    return ut


# --- Siste kvartalsrapport ---

def _tekst(rå):
    """HTML til lesbar tekst: avsnitt og tabellrader på egne linjer."""
    s = rå.decode("utf-8", "replace") if isinstance(rå, bytes) else rå
    s = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d|table)>", "\n", s)
    s = re.sub(r"(?i)</t[dh]>", " | ", s)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s)).replace("\xa0", " ")
    linjer = [" ".join(l.split()).strip(" |") for l in s.splitlines()]
    return "\n".join(l for l in linjer if l and not re.fullmatch(r"[|\s$%()—–-]*", l))


def cik_for(ticker):
    """SEC-nummeret til en ticker, fra SECs egen liste (BRK.B heter BRK-B der)."""
    liste = _buffer("company_tickers.json", 7 * 86400, lambda: json.loads(hent(f"{SEC}/files/company_tickers.json")))
    alle = {v["ticker"].upper(): int(v["cik_str"]) for v in liste.values()}
    return alle.get(ticker.upper().replace(".", "-"))


def _vedlegg(cik, nr):
    """[(type, beskrivelse, url)] for dokumentene i en innlevering hos SEC."""
    mappe = f"{SEC}/Archives/edgar/data/{cik}/{nr.replace('-', '')}"
    side = hent(f"{mappe}/{nr}-index.htm").decode("utf-8", "replace")
    ut = []
    for rad in re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", side):
        celler = [html.unescape(re.sub(r"<[^>]+>", "", c)).strip() for c in re.findall(r"(?is)<td[^>]*>(.*?)</td>", rad)]
        lenke = re.search(r'href="([^"]+)"', rad)
        if len(celler) >= 4 and lenke and not lenke.group(1).endswith(".txt"):
            ut.append((celler[3].upper(), celler[1], SEC + lenke.group(1).replace("/ix?doc=", "")))
    return ut


KVARTAL = re.compile(r"(?i)\b(quarter|quarterly|interim|Q[1-4]\b|first half|half[- ]year|six months|nine months|results)")


def sec_kvartal(ticker, maks_dager=200):
    """Siste børsmelding med kvartalstall hos SEC: {dato, skjema, url, tekst} eller None.
    Amerikanske selskaper leverer den som 8-K (punkt 2.02), utenlandske som 6-K med pressemeldingen som vedlegg."""
    cik = cik_for(ticker)
    if not cik:
        return None
    r = json.loads(hent(f"https://data.sec.gov/submissions/CIK{cik:010d}.json"))["filings"]["recent"]
    for i, skjema in enumerate(r["form"]):
        dato = r["filingDate"][i]
        if (date.today() - date.fromisoformat(dato)).days > maks_dager:
            break
        if skjema == "8-K" and "2.02" in (r["items"][i] or ""):
            pass
        elif skjema != "6-K":
            continue
        try:
            dok = _vedlegg(cik, r["accessionNumber"][i])
        except Exception:
            continue
        kandidater = [d for d in dok if d[0].startswith("EX-99")] or ([d for d in dok if d[0] == "6-K"] if skjema == "6-K" else [])
        for _, beskrivelse, url in kandidater[:3]:
            try:
                tekst = _tekst(hent(url))
            except Exception:
                continue
            if skjema == "8-K" or KVARTAL.search(beskrivelse + " " + tekst[:1500]):
                return {"dato": dato, "skjema": skjema, "url": url, "tekst": tekst}
    return None


NORSK_KVARTAL = re.compile(r"(?i)(\bQ[1-4]\b|kvartal|quarter|interim|delårs|halvår|half[- ]year|resultat|results)")


def newsweb_kvartal(ticker, maks_dager=200):
    """Siste kvartalsmelding på NewsWeb for et norsk selskap: {dato, skjema, url, tekst} eller None."""
    from datetime import timedelta
    from . import norge
    rad = next((x for x in norge.liste() if x["ticker"] == ticker), None)
    if not rad:
        return None
    fra = date.today() - timedelta(days=maks_dager)
    meldinger = []
    while fra <= date.today():   # NewsWeb gir høyst 90 dager om gangen
        til = min(fra + timedelta(days=90), date.today())
        meldinger += norge._newsweb(f"list?issuer={rad['newsweb']}&fromDate={fra}&toDate={til}")["messages"]
        fra = til + timedelta(days=1)
    for m in sorted(meldinger, key=lambda m: m["publishedTime"], reverse=True):
        if NORSK_KVARTAL.search(m["title"]) and not norge.INNSIDE.search(m["title"]):
            tekst = norge.melding(m["messageId"])
            return {"dato": m["publishedTime"][:10], "skjema": "NewsWeb", "url": f"https://newsweb.oslobors.no/message/{m['messageId']}",
                    "tekst": tekst}
    return None


def kvartalsrapport(ticker):
    try:
        k = newsweb_kvartal(ticker) if ticker.endswith(".OL") else sec_kvartal(ticker)
    except Exception as e:
        return {"feil": str(e)}
    return k


# Standardtekst i pressemeldingene etter selve tallene og utsiktene
SLUTT = re.compile(r"(?im)^(earnings |investor |)(conference call|webcast)\b|^about [A-Z]|^forward[- ]looking statements|"
                   r"^cautionary (note|statement)|^safe harbor|^non-gaap financial measures$")


def utdrag(tekst, maks=UTDRAG):
    """Begynnelsen av pressemeldingen, uten standardteksten om telefonmøte, selskapet og forbehold."""
    m = SLUTT.search(tekst, 1500)
    return tekst[:min(m.start() if m else maks, maks)].strip()


def nyheter(ticker, dager=180, maks=12):
    """[(dato, utgiver, tittel, lenke)] for ferske nyheter om aksjen fra Yahoo Finance, nyeste først."""
    sok = ticker.replace(".OL", "")
    try:
        d = json.loads(hent(f"https://query1.finance.yahoo.com/v1/finance/search?q={ticker}&quotesCount=0&newsCount=40",
                            {"User-Agent": "Mozilla/5.0"}, forsok=2, timeout=30))
    except Exception:
        return []
    grense, ut, sett = time.time() - dager * 86400, [], set()
    for n in d.get("news", []):
        if n.get("providerPublishTime", 0) < grense or n["title"] in sett:
            continue
        if ticker not in (n.get("relatedTickers") or []) and sok not in n["title"]:
            continue
        sett.add(n["title"])
        ut.append((date.fromtimestamp(n["providerPublishTime"]).isoformat(), n.get("publisher", ""), n["title"], n.get("link", "")))
    return ut[:maks]


def grunnlag(r):
    """Alt som trengs for å skrive analysen: modellens tall (samme tekst som API-et får) og siste kvartalsrapport."""
    t = r["ticker"]
    k = _buffer(f"kvartal-{t}.json", 86400, lambda: kvartalsrapport(t) or {})
    sted = r.get("land") or "USA"
    linjer = [f"=== {t}: {r['navn']} ({sted}, {r.get('sektor_no') or r.get('sektor')}, {r.get('bransje') or 'ukjent bransje'}) ===",
              tekster.prompt(r).rsplit("\n\n", 1)[0]]
    gammel = eksisterende(t)
    if gammel:
        linjer.append(f"Forrige analyse skrevet {gammel.get('oppdatert')} da kursen var {gammel.get('kurs_da')}.")
    if k.get("tekst"):
        linjer.append(f"Siste kvartalsrapport: {k['skjema']} levert {k['dato']}, {k['url']}\n--- utdrag ---\n{utdrag(k['tekst'])}\n--- slutt på utdrag ---")
    else:
        linjer.append(f"Siste kvartalsrapport: ikke funnet automatisk{' (' + k['feil'] + ')' if k.get('feil') else ''}. Søk den opp på nettet.")
    n = _buffer(f"nyheter-{t}.json", 86400, lambda: nyheter(t))
    linjer.append("Ferske nyheter (titler fra Yahoo Finance, nyeste først):\n" + ("\n".join(f"{d} {u}: {tittel} {lenke}" for d, u, tittel, lenke in n)
                                                                               if n else "ingen funnet"))
    return "\n".join(linjer)


# --- Lagring ---

FORBUDT = re.compile(r"(?i)kjøpskurs|kjøp under")
MODELLVERDI = re.compile(r"(?i)beregnet verdi|beregnede verdi|verdien med \d+ ?% margin")


BELOP = re.compile(r"(?i)(\$\s?\d|\d[\d\s.,]*\s*(millioner|milliarder|mill\.|mrd\.)?\s*(dollar|kroner|euro|pund)\b)")
MAKS_ORD_KORT = 130


def kontroller(beskrivelse, kort, makro):
    """Liste med feil i teksten. Tom liste betyr at den kan lagres."""
    feil, alt = [], f"{beskrivelse}\n\n{kort}\n\n{makro}"
    if not beskrivelse.strip():
        feil.append("beskrivelsen mangler")
    if not kort.strip():
        feil.append("kortversjonen mangler")
    else:
        if re.search(r"\n\s*\n", kort.strip()):
            feil.append("kortversjonen skal være ett avsnitt")
        if len(kort.split()) > MAKS_ORD_KORT:
            feil.append(f"kortversjonen har {len(kort.split())} ord, høyst {MAKS_ORD_KORT}")
        if BELOP.search(kort):
            feil.append("kortversjonen har beløp: " + ", ".join(m.group(0).strip() for m in BELOP.finditer(kort)))
        if "forutsetter" not in kort:
            feil.append("kortversjonen sier ikke hva dagens kurs forutsetter")
    avsnitt = [a.strip() for a in re.split(r"\n\s*\n", makro) if a.strip()]
    if len(avsnitt) != len(tekster.ETIKETTER):
        feil.append(f"makroanalysen har {len(avsnitt)} avsnitt, skal ha {len(tekster.ETIKETTER)}")
    else:
        feil += [f"avsnitt {i} skal begynne med «{e}:»" for i, (a, e) in enumerate(zip(avsnitt, tekster.ETIKETTER), 1)
                 if not a.startswith(e + ": ")]
        if "forutsetter" not in avsnitt[-1]:
            feil.append("konklusjonen sier ikke hva dagens kurs forutsetter")
        fcf = [a for a, e in zip(avsnitt, tekster.ETIKETTER) if e.startswith("Fri kontantstrøm")]
        if not all("fri kontantstrøm per aksje" in a.lower() for a in fcf):
            feil.append("avsnittene om fri kontantstrøm skal handle om fri kontantstrøm per aksje")
    if tekster.personlige_ord(alt):
        feil.append("personlige ord: " + ", ".join(tekster.personlige_ord(alt)))
    if FORBUDT.search(alt):
        feil.append("bruker «kjøpskurs» eller «kjøp under»")
    if MODELLVERDI.search(alt):
        feil.append("nevner modellens beregnede verdi eller verdien med margin")
    if re.search(r"(?m)^\s*([-*•#]|\d+\.\s)", alt) or "**" in alt:
        feil.append("punktliste, overskrift eller fet skrift")
    return feil


def lagre(r, tekst, modell, idag=None):
    beskrivelse, kort, makro = tekster.deler(tekst)
    makro = "\n\n".join(" ".join(a.split()) for a in re.split(r"\n\s*\n", makro) if a.strip())
    beskrivelse, kort = " ".join(beskrivelse.split()), " ".join(kort.split())
    feil = kontroller(beskrivelse, kort, makro)
    if feil:
        raise ValueError("; ".join(feil))
    ut = {"ticker": r["ticker"], "beskrivelse": beskrivelse, "kort": kort, "makro": makro,
          "oppdatert": (idag or date.today()).strftime("%d.%m.%Y"), "kurs_da": r.get("kurs"), "modell": modell}
    k = _buffer(f"kvartal-{r['ticker']}.json", 30 * 86400, lambda: {})
    if k.get("url"):
        ut["kvartalsrapport"] = {"dato": k["dato"], "url": k["url"]}
    os.makedirs(tekster.MAPPE, exist_ok=True)
    with open(os.path.join(tekster.MAPPE, f"{r['ticker']}.json"), "w", encoding="utf-8") as f:
        json.dump(ut, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return ut


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=DATA, help="data.json fra nettsiden (standard) eller en fil")
    sub = ap.add_subparsers(dest="kommando", required=True)
    l = sub.add_parser("liste", help="kvalitetsaksjene som skal ha ny analyse, billigst først")
    l.add_argument("--alle", action="store_true", help="vis alle kvalitetsaksjene med alderen på analysen")
    l.add_argument("--maks-alder", type=int, default=MAKS_ALDER)
    g = sub.add_parser("grunnlag", help="tallene og siste kvartalsrapport for aksjene")
    g.add_argument("tickers", nargs="+")
    s = sub.add_parser("lagre", help="kontroller og lagre en tekst i formatet BESKRIVELSE: … MAKRO: …")
    s.add_argument("ticker")
    s.add_argument("fil")
    s.add_argument("--modell", default="claude-opus-5-5", help="modellen som skrev teksten")
    a = ap.parse_args(argv)
    data = les_data(a.data)
    per_ticker = {r["ticker"]: r for r in data["selskaper"]}
    if a.kommando == "liste":
        rader = kvalitetsaksjer(data) if a.alle else skal_skrives(data, a.maks_alder)
        for i, r in enumerate(rader, 1):
            x = alder(eksisterende(r["ticker"]))
            print(f"{i:3} {r['ticker']:9} {r['kurs_mot_verdi']:.2f}  {'mangler' if x is None else f'{x} dager'}  {r['navn']}")
        print(f"{len(rader)} av {len(kvalitetsaksjer(data))} kvalitetsaksjer{'' if a.alle else ' skal ha ny analyse'}.", file=sys.stderr)
    elif a.kommando == "grunnlag":
        for t in a.tickers:
            r = per_ticker.get(t.upper())
            print(grunnlag(r) if r else f"=== {t}: finnes ikke i data.json ===", end="\n\n")
    else:
        r = per_ticker.get(a.ticker.upper())
        if not r:
            sys.exit(f"{a.ticker} finnes ikke i data.json")
        with open(a.fil, encoding="utf-8") as f:
            tekst = f.read()
        try:
            ut = lagre(r, tekst, a.modell)
        except ValueError as e:
            sys.exit(f"{a.ticker}: ikke lagret: {e}")
        print(f"{a.ticker}: lagret ({len(ut['beskrivelse'])} + {len(ut['makro'])} tegn)")


if __name__ == "__main__":
    main()
