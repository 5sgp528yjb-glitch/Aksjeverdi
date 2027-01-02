"""Makroanalysene uten API: Claude skriver dem i en Claude Code-økt (planlagt oppgave hver måned), så de koster ingenting ekstra.

  python -m aksjeverdi.makro liste [--alle]          # kvalitetsaksjene som skal ha ny analyse, billigst først
  python -m aksjeverdi.makro grunnlag DXC MAT        # modellens tall og utdrag av siste kvartalsrapport for hver aksje
  python -m aksjeverdi.makro scenario DXC 5 10 -3 --normalt 2.10   # hva kursen forutsetter, og verdien med 5, 10 og −3 % vekst fra normalt nivå
  python -m aksjeverdi.makro lagre DXC utkast.txt    # kontrollerer teksten og skriver tekster/DXC.json

Teksten skrives etter reglene i tekster.SYSTEM, i formatet «BESKRIVELSE: … KORT: … FØLG MED: … ENDRET: … ANSLAG: … MAKRO: …».
Aksjesiden viser hva som er endret siden forrige analyse, kortversjonen og den detaljerte analysen bak knappen «Detaljert makro». Siste kvartalsrapport hentes fra SEC
(børsmeldingen med kvartalstallene, 8-K eller 6-K) og for norske selskaper fra NewsWeb. En aksje skal ha ny analyse når den mangler
eller er eldre enn 20 dager. Knappen «Lag ny analyse» på aksjesiden bruker fortsatt API-et (tekster.py), og bare når noen trykker.
"""
import argparse, html, json, os, re, sys, tempfile, time
from datetime import date, datetime
from . import kvalitet, tekster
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
    return tekster.les_tekst(ticker)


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



# --- Nøkkeltall fra SEC (XBRL) ---
# Siste kvartal mot samme kvartal i fjor, og hittil i regnskapsåret mot samme periode i fjor. Kontantstrømmen rapporteres
# hittil i året, så den sammenlignes slik. Fjerde kvartal finnes bare i årsrapporten og regnes ut som året minus ni måneder.

NOKKEL = [
    ("Omsetning", ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "RevenueFromContractWithCustomerIncludingAssessedTax",
                   "SalesRevenueNet", "SalesRevenueGoodsNet", "Revenue"], "kvartal"),
    ("Driftsresultat", ["OperatingIncomeLoss", "ProfitLossFromOperatingActivities"], "kvartal"),
    ("Nettoresultat", ["NetIncomeLoss", "ProfitLoss", "ProfitLossAttributableToOwnersOfParent"], "kvartal"),
    ("Kontantstrøm fra drift", ["NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByOperatingActivities",
                                "CashFlowsFromUsedInOperatingActivities"], "hittil"),
    ("Investeringer i anlegg", ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets",
                                "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities"], "hittil"),
    ("Aksjebasert lønn", ["ShareBasedCompensation", "AdjustmentsForSharebasedPayments"], "hittil"),
    ("Tilbakekjøp", ["PaymentsForRepurchaseOfCommonStock", "PaymentsToAcquireOrRedeemEntitysShares"], "hittil"),
    ("Utbytte", ["PaymentsOfDividendsCommonStock", "PaymentsOfDividends", "DividendsPaidClassifiedAsFinancingActivities",
                 "DividendsPaid"], "hittil"),
]


def _serie(fakta, konsepter):
    """{(start, slutt): verdi} for konseptet med de nyeste tallene (siste innlevering vinner), og enheten."""
    beste = None
    for k in konsepter:
        for tax in ("us-gaap", "ifrs-full"):
            for enhet, poster in fakta.get("facts", {}).get(tax, {}).get(k, {}).get("units", {}).items():
                poster = [p for p in poster if "start" in p and p.get("val") is not None]
                if poster and (beste is None or max(p["end"] for p in poster) > beste[0]):
                    beste = (max(p["end"] for p in poster), enhet, poster)
    if not beste:
        return {}, None
    ut = {}
    for p in sorted(beste[2], key=lambda p: p.get("filed", "")):
        ut[(date.fromisoformat(p["start"]), date.fromisoformat(p["end"]))] = p["val"]
    return ut, beste[1]


def _finn(serie, slutt, dager, slakk=12):
    """Verdien for perioden som slutter nær `slutt` og varer omtrent `dager` dager."""
    for (a, b), v in serie.items():
        if abs((b - slutt).days) <= slakk and abs((b - a).days - dager) <= slakk:
            return v
    return None


def _kvartal(serie, slutt):
    v = _finn(serie, slutt, 91)
    if v is None:   # fjerde kvartal: året minus ni måneder
        aar, ni = _finn(serie, slutt, 364), None
        if aar is not None:
            start = next(a for (a, b), x in serie.items() if abs((b - slutt).days) <= 12 and abs((b - a).days - 364) <= 12)
            ni = next((x for (a, b), x in serie.items() if abs((a - start).days) <= 12 and abs((b - a).days - 273) <= 12), None)
        v = aar - ni if aar is not None and ni is not None else None
    return v


def _mill(v):
    return f"{v / 1e6:,.1f}".replace(",", " ").replace(".", ",") + " mill."


def _endring(ny, gammel):
    if ny is None or not gammel or (ny < 0) != (gammel < 0):
        return ""
    return f", {(ny / gammel - 1) * 100:+.1f} %".replace(".", ",").replace("+", "+").replace("-", "−")


def nokkeltall_kvartal(fakta):
    """Linjer med siste kvartal og hittil i år mot samme periode i fjor, fra selskapets XBRL-tall hos SEC."""
    from datetime import timedelta
    serier = {navn: (_serie(fakta, k), hvordan) for navn, k, hvordan in NOKKEL}
    slutt = max((b for (s, _), _h in serier.values() for (_, b) in s), default=None)
    if not slutt:
        return []
    ifjor = slutt - timedelta(days=364)
    enhet = next((e for (s, e), _h in serier.values() if e), "USD")
    hittil = max(((b - a).days for (s, _), _h in serier.values() for (a, b) in s if abs((b - slutt).days) <= 12 and (b - a).days < 400),
                 default=0)
    mnd = round(hittil / 30.4)
    linjer = [f"Nøkkeltall fra SEC (XBRL), siste periode til {slutt}, beløp i {enhet}:"]
    kvartal, hit = [], []
    for navn, ((s, _), hvordan) in serier.items():
        if not s:
            continue
        if hvordan == "kvartal":
            v, f = _kvartal(s, slutt), _kvartal(s, ifjor)
            if v is not None:
                kvartal.append(f"{navn} {_mill(v)} (i fjor {_mill(f) if f is not None else 'ukjent'}{_endring(v, f)})")
        else:
            v, f = _finn(s, slutt, hittil), _finn(s, ifjor, hittil)
            if v is not None:
                hit.append(f"{navn} {_mill(v)} (i fjor {_mill(f) if f is not None else 'ukjent'}{_endring(v, f)})")
    if kvartal:
        linjer.append("Siste kvartal mot samme kvartal i fjor: " + "; ".join(kvartal) + ".")
    if hit:
        linjer.append(f"Hittil i regnskapsåret ({mnd} mnd) mot samme periode i fjor: " + "; ".join(hit) + ".")
    aksjer, _ = _serie(fakta, ["WeightedAverageNumberOfDilutedSharesOutstanding"])
    if not aksjer:
        aksjer = {}
        for tax in ("us-gaap", "ifrs-full"):
            for k in ("WeightedAverageNumberOfDilutedSharesOutstanding", "WeightedAverageShares", "AdjustedWeightedAverageShares"):
                for p in fakta.get("facts", {}).get(tax, {}).get(k, {}).get("units", {}).get("shares", []):
                    if "start" in p:
                        aksjer[(date.fromisoformat(p["start"]), date.fromisoformat(p["end"]))] = p["val"]
    na = _finn(aksjer, slutt, 91) or _finn(aksjer, slutt, hittil)
    if na:
        deler = []
        for aar in (1, 3):
            da = _finn(aksjer, slutt - timedelta(days=364 * aar), 91, 20) or _finn(aksjer, slutt - timedelta(days=364 * aar), hittil, 20)
            if da:
                deler.append(f"{(na / da - 1) * 100:+.1f} % på {aar} år".replace(".", ",").replace("-", "−"))
        linjer.append(f"Utvannet antall aksjer i snitt siste periode: {_mill(na).replace(' mill.', '')} millioner"
                      + (f" ({', '.join(deler)})." if deler else "."))
    return linjer


def sec_nokkeltall(ticker):
    if ticker.endswith(".OL"):
        return []
    cik = cik_for(ticker)
    if not cik:
        return []
    from . import edgar
    try:
        return nokkeltall_kvartal(edgar.hent_fakta(cik))
    except Exception as e:
        return [f"Nøkkeltall fra SEC: ikke tilgjengelig ({e})."]

def kursutvikling(ticker):
    """Én linje om kursen siste år fra Yahoo Finance: endring på ett år og høyeste og laveste sluttkurs per uke."""
    from datetime import timezone
    try:
        d = json.loads(hent(f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range=1y&interval=1wk",
                            {"User-Agent": "Mozilla/5.0"}, forsok=2, timeout=30))["chart"]["result"][0]
    except Exception:
        return []
    rader = [(datetime.fromtimestamp(t, timezone.utc).date(), k) for t, k in zip(d["timestamp"], d["indicators"]["quote"][0]["close"]) if k]
    if len(rader) < 10:
        return []
    hoy, lav, siste = max(rader, key=lambda x: x[1]), min(rader, key=lambda x: x[1]), rader[-1][1]
    tall = lambda x: f"{x:.2f}".replace(".", ",")
    pst = lambda a, b: f"{(a / b - 1) * 100:+.0f} %".replace("-", "−")
    return [f"Kursen siste år (ukeslutt, Yahoo Finance): {pst(siste, rader[0][1])} på ett år, høyeste {tall(hoy[1])} ({hoy[0]}, "
            f"nå {pst(siste, hoy[1])} fra toppen), laveste {tall(lav[1])} ({lav[0]})."]


def fcf_aar(r, h):
    """Linje med fri kontantstrøm per aksje for hvert regnskapsår (fra grafer/<TICKER>.json) og siste 12 måneder.
    Modellens utgangspunkt er snittet av siste 12 måneder og de to siste hele årene, så siste 12 måneder = 3 x snitt - de to årene."""
    aar, fps = (h or {}).get("aar") or [], (h or {}).get("fcf_ps") or []
    par = [(a, f) for a, f in zip(aar, fps) if f is not None][-5:]
    if len(par) < 2:
        return []
    snitt = r.get("fcf_per_aksje_siste") if r.get("normalisert") else r.get("fcf_per_aksje")
    tekst = ", ".join(f"{a} {tekster._k2(f)}" for a, f in par)
    ttm = f"; siste 12 måneder omtrent {tekster._k2(3 * snitt - par[-1][1] - par[-2][1])}" if snitt else ""
    return [f"Fri kontantstrøm per aksje per regnskapsår (modellens definisjon, etter aksjebasert lønn): {tekst}{ttm}. "
            "Si «snittet av de siste 12 månedene og de to siste regnskapsårene» når utgangspunktet beskrives, ikke «de siste 12 månedene»."]


def fcf_historikk(r):
    try:
        h = tekster.les(f"{DATA.rsplit('/', 1)[0]}/grafer/{r['ticker']}.json")
    except Exception as e:   # nettverk eller manglende fil: grunnlaget kan skrives uten
        return [f"Fri kontantstrøm per år: ikke hentet ({e})."]
    return fcf_aar(r, h)


def grunnlag(r):
    """Alt som trengs for å skrive analysen: modellens tall (samme tekst som API-et får) og siste kvartalsrapport."""
    t = r["ticker"]
    k = _buffer(f"kvartal-{t}.json", 86400, lambda: kvartalsrapport(t) or {})
    sted = r.get("land") or "USA"
    linjer = [f"=== {t}: {r['navn']} ({sted}, {r.get('sektor_no') or r.get('sektor')}, {r.get('bransje') or 'ukjent bransje'}) ===",
              tekster.prompt(r).rsplit("\n\n", 1)[0]]
    if k.get("tekst"):
        linjer.append(f"Siste kvartalsrapport: {k['skjema']} levert {k['dato']}, {k['url']}\n--- utdrag ---\n{utdrag(k['tekst'])}\n--- slutt på utdrag ---")
    else:
        linjer.append(f"Siste kvartalsrapport: ikke funnet automatisk{' (' + k['feil'] + ')' if k.get('feil') else ''}. Søk den opp på nettet.")
    linjer += _buffer(f"fcf-{t}.json", 6 * 3600, lambda: fcf_historikk(r))
    linjer += _buffer(f"nokkel-{t}.json", 86400, lambda: sec_nokkeltall(t))
    linjer += _buffer(f"kurs-{t}.json", 6 * 3600, lambda: kursutvikling(t))
    n = _buffer(f"nyheter-{t}.json", 86400, lambda: nyheter(t))
    linjer.append("Ferske nyheter (titler fra Yahoo Finance, nyeste først):\n" + ("\n".join(f"{d} {u}: {tittel} {lenke}" for d, u, tittel, lenke in n)
                                                                               if n else "ingen funnet"))
    return "\n".join(linjer)


# --- Scenarier ---

def vekst_for_verdi(base, verdi, r, evig):
    """Veksten i året de neste fem årene som gir `verdi` regnet fra `base`, med samme verdimodell som nettsiden."""
    lo, hi = -0.5, 1.0
    for _ in range(100):
        m = (lo + hi) / 2
        if kvalitet.verdi_med_vekst(base, m, r, evig) < verdi:
            lo = m
        else:
            hi = m
    return (lo + hi) / 2


def sammenlign(base, normalt):
    """Hvordan modellens utgangspunkt står mot dagens nivå, med ordene analysen bruker."""
    d = base / normalt - 1
    if abs(d) <= 0.03:
        return "omtrent det samme som"
    ord_ = "lavere enn" if d < 0 else "høyere enn"
    return ("litt " if abs(d) <= 0.10 else "" if abs(d) <= 0.25 else "mye ") + ord_


def vurdering(kurs, verdi):
    """Vurderingen ut fra kursen mot verdien med den mest sannsynlige veksten."""
    d = kurs / verdi - 1
    if d <= -0.175:
        return "billig"
    if d <= -0.10:
        return "litt billig"
    if d < 0.10:
        return "rimelig priset"
    return "litt dyr" if d < 0.175 else "dyr"


def scenarier(r, normalt=None, vekster=(), krav=None):
    """Tallene til KORT, «Fri kontantstrøm framover» og konklusjonen. Vekstene regnes fra det normale nivået (dagens nivå),
    og for hver gis veksten fra modellens utgangspunkt som gir samme verdi, fri kontantstrøm per aksje om fem år og verdien i dag.
    krav: et annet avkastningskrav i tillegg, f.eks. 0.09 for aksjer som får 11 % fordi de er gjeldstunge."""
    base, kurs, rk, evig = r["fcf_per_aksje"], r["kurs"], r["krav"], r["evig_vekst"]
    normalt = normalt or base
    g_kurs = vekst_for_verdi(base, kurs, rk, evig)
    ut = {"base": base, "normalt": normalt, "kurs": kurs, "krav": rk, "evig": evig, "utgangspunkt": sammenlign(base, normalt),
          "forutsetter": g_kurs, "forutsetter_om_fem": base * (1 + g_kurs) ** 5,
          "forutsetter_normalt": vekst_for_verdi(normalt, kurs, rk, evig), "scenarier": []}
    for g in vekster:
        verdi = kvalitet.verdi_med_vekst(normalt, g, rk, evig)
        lik = vekst_for_verdi(base, verdi, rk, evig)
        s = {"vekst": g, "fra_utgangspunkt": lik, "om_fem": base * (1 + lik) ** 5, "verdi": verdi,
             "kurs_mot_verdi": kurs / verdi - 1, "vurdering": vurdering(kurs, verdi), "anslag": round(lik * 200) / 2}
        if krav:
            s["verdi_annet_krav"] = kvalitet.verdi_med_vekst(normalt, g, krav, evig)
        ut["scenarier"].append(s)
    return ut


def _tall(x, des=2):
    return f"{x:,.{des}f}".replace(",", " ").replace(".", ",")


def vis_scenarier(t, u, krav=None):
    """Tekst med tallene fra scenarier(), i samme form som analysen bruker dem."""
    p = lambda x, des=1: _tall(x * 100, des) + " %"
    ut = [f"{t}: kurs {_tall(u['kurs'])}, avkastningskrav {p(u['krav'])}, evig vekst {p(u['evig'])}",
          f"Modellens utgangspunkt {_tall(u['base'])} mot normalt nivå {_tall(u['normalt'])}: utgangspunktet er {u['utgangspunkt']} dagens nivå.",
          f"Dagens kurs forutsetter {p(u['forutsetter'])} i året fra utgangspunktet (til {_tall(u['forutsetter_om_fem'])} om fem år) "
          f"og {p(u['forutsetter_normalt'])} fra det normale nivået."]
    for s in u["scenarier"]:
        retning = "under" if s["kurs_mot_verdi"] < 0 else "over"
        ut.append(f"{s['vekst'] * 100:+.1f}".replace(".", ",") + f" % fra normalt nivå: {p(s['fra_utgangspunkt'], 2)} fra utgangspunktet, {_tall(s['om_fem'])} om fem år, "
                  f"verdi {_tall(s['verdi'])}, kursen {abs(s['kurs_mot_verdi']) * 100:.0f} % {retning} verdien ({s['vurdering']}), "
                  f"ANSLAG {_tall(s['anslag'], 1).replace(',0', '')}")
        if krav:
            ut.append(f"   med {p(krav, 1).replace(',0 %', ' %')} avkastningskrav: verdi {_tall(s['verdi_annet_krav'])}")
    return "\n".join(ut)


# --- Lagring ---

FORBUDT = re.compile(r"(?i)kjøpskurs|kjøp under")
MODELLVERDI = re.compile(r"(?i)beregnet verdi|beregnede verdi|verdien med \d+ ?% margin")


BELOP = re.compile(r"(?i)(\$\s?\d|\d[\d\s.,]*\s*(millioner|milliarder|mill\.|mrd\.)?\s*(dollar|kroner|euro|pund)\b)")
MAKS_ORD_KORT = 130


def kontroller(d, forrige=False):
    """Liste med feil i en analyse (delene fra tekster.deler). Tom liste betyr at den kan lagres.
    forrige: det finnes en tidligere analyse, så ENDRET må være med."""
    feil, kort, makro = [], d.get("kort", ""), d.get("makro", "")
    alt = "\n\n".join(d.get(k) or "" for k in ("beskrivelse", "kort", "folg", "endret", "makro"))
    if not d.get("beskrivelse", "").strip():
        feil.append("beskrivelsen mangler")
    if not kort.strip():
        feil.append("kortversjonen mangler")
    else:
        if re.search(r"\n\s*\n", kort.strip()):
            feil.append("kortversjonen skal være ett avsnitt")
        if len(kort.split()) > MAKS_ORD_KORT:
            feil.append(f"kortversjonen har {len(kort.split())} ord, høyst {MAKS_ORD_KORT}")
        if "forutsetter" not in kort:
            feil.append("kortversjonen sier ikke hva dagens kurs forutsetter")
    for navn, k in (("kortversjonen", "kort"), ("endret", "endret")):
        if BELOP.search(d.get(k) or ""):
            feil.append(f"{navn} har beløp: " + ", ".join(m.group(0).strip() for m in BELOP.finditer(d[k])))
    if not (d.get("folg") or "").strip():
        feil.append("FØLG MED mangler")
    if forrige and not (d.get("endret") or "").strip():
        feil.append("ENDRET mangler, men det finnes en forrige analyse")
    if d.get("anslag") is None:
        feil.append("ANSLAG mangler")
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
    """Kontrollerer teksten og skriver tekster/<TICKER>.json. ENDRET kreves når det finnes en forrige analyse
    (en analyse som rettes samme dag, erstattes bare)."""
    d = tekster.deler(tekst)
    idag = idag or date.today()
    g = eksisterende(r["ticker"])
    feil = kontroller(d, forrige=tekster.teller_som_forrige(g, idag.strftime("%d.%m.%Y")) or bool(g and g.get("historikk")))
    if feil:
        raise ValueError("; ".join(feil))
    k = _buffer(f"kvartal-{r['ticker']}.json", 30 * 86400, lambda: {})
    ut = tekster.bygg(r, d, modell, idag, {"dato": k["dato"], "url": k["url"]} if k.get("url") else None)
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
    sc = sub.add_parser("scenario", help="hva kursen forutsetter, og verdien ved ulike vekstrater fra et normalt nivå")
    sc.add_argument("ticker")
    sc.add_argument("vekster", nargs="*", type=float, help="vekst i prosent i året fra det normale nivået, mest sannsynlig først, f.eks. 5 10 -3")
    sc.add_argument("--normalt", type=float, help="normalt nivå for fri kontantstrøm per aksje i dag (standard: modellens utgangspunkt)")
    sc.add_argument("--krav", type=float, help="et avkastningskrav til i prosent, f.eks. 9 for aksjer som får 11 % fordi de er gjeldstunge")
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
    elif a.kommando == "scenario":
        r = per_ticker.get(a.ticker.upper())
        if not r or not r.get("fcf_per_aksje") or r["fcf_per_aksje"] <= 0:
            sys.exit(f"{a.ticker} finnes ikke i data.json eller mangler positiv fri kontantstrøm per aksje")
        krav = a.krav / 100 if a.krav else None
        print(vis_scenarier(r["ticker"], scenarier(r, a.normalt, [v / 100 for v in a.vekster], krav), krav))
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
