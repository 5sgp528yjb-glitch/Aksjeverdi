"""Norske selskaper på Oslo Børs som ikke rapporterer til SEC (norge.csv).

Regnskapene kommer fra årsrapportene i det felles europeiske formatet ESEF, som er påbudt for børsnoterte selskaper. De samles
gratis på filings.xbrl.org, med samme IFRS-merkelapper som SEC bruker. Hver årsrapport har tall for to år, så rapportene for
2021-2025 gir de seks årene modellen krever.

Tallene lagres i norge_regnskap.json, så screeneren ikke er avhengig av at nettstedet svarer. Oppdatere (én gang i året, i mai):
  python -m aksjeverdi.norge                    # alle selskapene, bare nye årsrapporter lastes ned
  python -m aksjeverdi.norge --tickers KOG.OL
Kjøringen skriver ut hva som mangler, og hvor tallene avviker fra Yahoo. Se over dette før filen legges inn.

Kurs og verdi er i kroner. Regnskap i euro, dollar eller danske kroner regnes om med dagens kurs for alle år.
"""
import argparse, csv, json, os, re, sys, time
from datetime import date, timedelta
from urllib.parse import quote, urljoin
from . import kurser, sec_inputs, utland
from .http import hent

MAPPE = os.path.dirname(os.path.abspath(__file__))
LISTE, FIL = os.path.join(MAPPE, "norge.csv"), os.path.join(MAPPE, "norge_regnskap.json")
KILDE, SKJEMA, KURSVALUTA = "https://filings.xbrl.org", "ESEF", "NOK"
HODER = {"User-Agent": "aksjeverdi-screener"}   # ikke SEC_USER_AGENT, som inneholder navn og e-post
BRUKT = {t for tagger in utland.IFRS.values() for t in tagger} | {
    t for liste in (utland.DRIFT, utland.INVESTERING, utland.IMMATERIELT, utland.INVESTERING_SAMLET, utland.LEIE, utland.RENTE_FINANS) for t in liste}
PETROLEUM = {"Oil & Gas E&P"}


def liste():
    with open(LISTE, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def les():
    if not os.path.exists(FIL):
        return {}
    with open(FIL, encoding="utf-8") as f:
        return json.load(f)


def selskaper():
    """Selskapene det er hentet regnskap for, på samme form som utland.europa()."""
    lagret = les()
    return [{**r, "cik": None, "cik_alt": [], "land": "NO", "skjema": SKJEMA, "aksjer_per_adr": 1.0, "adr_dato": "2000-01-01",
             "norsk": lagret[r["ticker"]]} for r in liste() if r["ticker"] in lagret]


# --- Lesing av en årsrapport (xBRL-JSON) ---

def _dag(tidspunkt):
    """Tidspunktene er midnatt etter siste dag: 2022-01-01T00:00:00 er slutten av 2021-12-31."""
    d = date.fromisoformat(tidspunkt[:10])
    return (d - timedelta(days=1) if "T" not in tidspunkt or tidspunkt[11:19] == "00:00:00" else d).isoformat()


def _enhet(u):
    """iso4217:NOK/xbrli:shares -> NOK/shares"""
    return "/".join(x.split(":")[-1] for x in u.split("/"))


def _poster(rapport):
    """(merkelapp, enhet, start, slutt, verdi) for alle tall som gjelder hele konsernet."""
    for f in rapport["facts"].values():
        d = f["dimensions"]
        if set(d) - {"concept", "entity", "period", "unit", "language"} or "unit" not in d or "period" not in d:
            continue   # fordelt på segment eller del av egenkapitalen, eller tekst
        try:
            verdi = float(f["value"])
        except (TypeError, ValueError):
            continue
        start, _, slutt = d["period"].rpartition("/")
        yield d["concept"], _enhet(d["unit"]), start[:10] or None, _dag(slutt), verdi


def les_rapport(rapport):
    """Tallene modellen bruker, som [merkelapp, enhet, start, slutt, verdi]."""
    return sorted({(k.split(":")[1], u, s or "", e, v) for k, u, s, e, v in _poster(rapport)
                   if k.startswith("ifrs-full:") and k.split(":")[1] in BRUKT})


def egne_linjer(rapport, monster=r"Purchase|Acquisition|Capital|Expenditure|Invest|Lease|Borrowing|Debt|Loan|Interest"):
    """Linjer selskapet har laget egne merkelapper for. Vises når noe mangler, så det kan føres inn for hånd."""
    return sorted({(k, s or "", e, v) for k, u, s, e, v in _poster(rapport)
                   if not k.startswith("ifrs-full:") and re.search(monster, k.split(":")[1])})


def fakta(lagret):
    """Rapportene på samme form som SECs companyfacts."""
    g = {}
    for r in lagret["rapporter"]:
        for tag, enhet, start, slutt, verdi in r["tall"]:
            g.setdefault(tag, {"units": {}})["units"].setdefault(enhet, []).append(
                {**({"start": start} if start else {}), "end": slutt, "val": verdi, "filed": r["innsendt"], "form": "20-F", "accn": r["periode"]})
    return {"entityName": lagret["navn"], "facts": {"ifrs-full": g}}


def mangler(d):
    """Hvorfor tallene ikke kan brukes, eller None. Uten investeringer ville modellen regnet dem som null og gitt for høy verdi."""
    if not d or len(d["years"]) < 6:
        return f"trenger minst 6 hele år med regnskap, har {len(d['years']) if d else 0}"
    navn = {"cfo": "kontantstrøm fra drift", "capex": "investeringer", "shares": "antall aksjer"}
    for felt, tekst in navn.items():
        aar = [str(y) for y, v in zip(d["years"][:6], d[felt][1:7]) if v is None]
        if aar:
            return f"mangler {tekst} for {', '.join(aar)}"
    aar = [str(y) for y, v in zip(d["years"][:5], d["eq_y"]) if v is None]
    return f"mangler egenkapital for {', '.join(aar)}" if aar else None


def merknad(s, valuta, regnskap):
    deler = ["Tallene er hentet fra årsrapportene i det europeiske formatet ESEF (filings.xbrl.org).",
             f"Bare årstall er med, siste regnskap er per {regnskap}. Nyere kvartalstall er ikke med.",
             "Kurs og verdi er i norske kroner per aksje."]
    if valuta != KURSVALUTA:
        deler.append(f"Regnskapet er i {valuta} og regnet om med dagens kurs, så beregnet verdi endrer seg også med valutakursen.")
    if s["bransje"] in utland.SKIP:
        deler.append("Investeringene er satt minst like høye som avskrivningene, fordi kjøp av skip ofte føres på en måte som ikke fanges opp.")
    if s["bransje"] in PETROLEUM:
        deler.append("Avkastningen på kapitalen (ROIC) er regnet med 21 % skatt, som for alle andre. Oljeselskaper på norsk sokkel betaler 78 %, så den er for høy.")
    deler.append("Modellen er bare testet på S&P 500, og avkastningskravet og den evige veksten er satt etter amerikanske forhold.")
    return " ".join(deler)


# --- Henting ---

def _navn(n):
    """Selskapsnavn uten selskapsform og tegn, for å finne samme selskap i registeret."""
    n = re.sub(r"[^\w ]", "", n.casefold().replace("/", ""))
    return " ".join(o for o in n.split() if o not in {"asa", "as", "ltd", "limited", "sa", "se", "pf", "plc"})


def register():
    """{navn: [årsrapporter]} for alle årsrapporter levert i Norge."""
    ut, side = {}, 1
    while True:
        svar = json.loads(hent(f"{KILDE}/api/filings?{quote('filter[country]')}=NO&include=entity&{quote('page[size]')}=500&{quote('page[number]')}={side}",
                               HODER, timeout=60))
        enheter = {(x["type"], x["id"]): x["attributes"] for x in svar.get("included", [])}
        for x in svar["data"]:
            ref = x["relationships"]["entity"]["data"]
            e = enheter.get((ref["type"], ref["id"]), {})
            ut.setdefault(_navn(e.get("name") or ""), []).append({**x["attributes"], "lei": e.get("identifier")})
        if len(svar["data"]) < 500:
            return ut
        side += 1


def velg_rapporter(innsendinger):
    """Én rapport per regnskapsår: færrest feil, deretter nyeste."""
    beste = {}
    for x in innsendinger:
        if x.get("json_url"):
            rang = (-(x.get("error_count") or 0), x.get("date_added") or "")
            if x["period_end"] not in beste or rang > beste[x["period_end"]][0]:
                beste[x["period_end"]] = (rang, x)
    return [x for _, (_, x) in sorted(beste.items())]


def innsendt(x):
    """Registeret kan ha lagt inn rapporten lenge etter at den kom. Fristen er 4 måneder etter årsslutt, og datoen brukes til
    å justere for aksjesplitter, så den settes aldri senere enn det."""
    frist = (date.fromisoformat(x["period_end"]) + timedelta(days=120)).isoformat()
    return min((x.get("date_added") or frist)[:10], frist)


def hent_selskap(rad, innsendinger, gammel=None):
    har = {r["url"]: r for r in (gammel or {}).get("rapporter", [])}
    rapporter, egne = [], []
    for x in velg_rapporter(innsendinger):
        r = har.get(x["json_url"])
        if not r:
            rapport = json.loads(hent(urljoin(KILDE, x["json_url"]), HODER, timeout=60))
            egne += egne_linjer(rapport)
            r = {"periode": x["period_end"], "innsendt": innsendt(x), "url": x["json_url"], "tall": [list(p) for p in les_rapport(rapport)]}
            time.sleep(0.5)
        rapporter.append(r)
    return {"navn": rad["navn"], "lei": innsendinger[0]["lei"], "rapporter": rapporter}, egne


# --- Kontroll ---

YAHOO = {"cfo": "OperatingCashFlow", "ni_y": "NetIncome", "eq_y": "StockholdersEquity", "capex": "CapitalExpenditure"}


def yahoo_tall(ticker):
    """{felt: {år: millioner}} for de siste fire årene, i regnskapets valuta."""
    typer = ",".join("annual" + t for t in YAHOO.values())
    svar = json.loads(hent(f"https://query1.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/{ticker}?symbol={ticker}"
                           f"&type={typer}&period1=1262304000&period2={int(time.time())}", HODER, timeout=30))
    per = {r["meta"]["type"][0]: r.get(r["meta"]["type"][0]) or [] for r in svar["timeseries"]["result"]}
    return {f: {int(p["asOfDate"][:4]): p["reportedValue"]["raw"] / 1e6 for p in per.get("annual" + t, []) if p} for f, t in YAHOO.items()}


def avvik(cf, d, yahoo, grense=0.05):
    """Linjer der årsrapporten og Yahoo er uenige. Kontantstrømmen sammenlignes før leie og renter trekkes fra."""
    g, valuta = cf["facts"]["ifrs-full"], utland.regnskapsvaluta(cf)
    drift = {p[1][:4]: x["val"] / 1e6 for (p, _), (_, x) in sorted(utland._velg(g, utland.DRIFT, valuta).items(), key=lambda q: q[0][1])}
    ut = []
    for felt, per_aar in yahoo.items():
        for aar, y in sorted(per_aar.items()):
            if aar not in d["years"]:
                continue
            i = d["years"].index(aar)
            v = drift.get(str(aar)) if felt == "cfo" else d[felt][i + 1] if felt == "capex" else d[felt][i]
            if v is None or abs(abs(v) - abs(y)) > grense * max(abs(y), 1):
                ut.append(f"{YAHOO[felt]} {aar}: {'mangler' if v is None else f'{v:.0f}'} her, {y:.0f} hos Yahoo")
    return ut


def kontroller(ticker, lagret):
    """(grunn til at selskapet ikke kan brukes, avvik fra Yahoo)"""
    cf = fakta(lagret)
    valuta = utland.regnskapsvaluta(cf)
    if valuta is None:
        return "mangler kontantstrøm fra drift", []
    _, splitter = kurser.yahoo_chart(ticker)
    til = utland.tilpass(cf, 1.0, "2000-01-01", splitter, {}, til=valuta)   # uten omregning, så tallene kan sammenlignes
    d = sec_inputs.inputs(*til[:2])
    return mangler(d), avvik(cf, d, yahoo_tall(ticker)) if d else []


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tickers")
    a = ap.parse_args(argv)
    valgt = {t.strip().upper() for t in a.tickers.split(",")} if a.tickers else None
    reg, lagret = register(), les()
    for rad in liste():
        t = rad["ticker"]
        if valgt and t not in valgt:
            continue
        treff = reg.get(_navn(rad["navn"]))
        if not treff:
            print(f"{t}: fant ingen årsrapport for «{rad['navn']}»")
            continue
        try:
            lagret[t], egne = hent_selskap(rad, treff, lagret.get(t))
            grunn, uenig = kontroller(t, lagret[t])
        except Exception as e:   # ett selskap skal ikke stoppe resten
            print(f"{t}: feilet ({e})", file=sys.stderr)
            continue
        print(f"{t}: {len(lagret[t]['rapporter'])} rapporter, {grunn or 'klar'}")
        for linje in uenig + ([f"egen linje: {x}" for x in egne] if grunn else []):
            print(f"    {linje}")
    with open(FIL, "w", encoding="utf-8") as f:
        json.dump(lagret, f, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


if __name__ == "__main__":
    main()
