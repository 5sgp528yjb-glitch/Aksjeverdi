"""Screener for kvalitetsaksjer med beregnet verdi og kursvarsel.

To moduser:
  python -m aksjeverdi.screener full     # hele S&P 500 og europeiske selskaper hos SEC: kvalitetsfilter + verdsettelse (ukentlig)
  python -m aksjeverdi.screener kurser   # bare nye kurser for alle selskapene (daglig)

Resultatet skrives til <ut>/data.json, som nettsiden (site/index.html) viser.
Når en kvalitetsaksje faller under verdien med sikkerhetsmargin for første gang, sendes et Telegram-varsel.
"""
import argparse, html, json, os, shutil, sys, time
from datetime import date, datetime, timedelta, timezone
from . import bransjer, edgar, egne_merkelapper, egne_regnskap, indekser, innside, kurser, kvalitet, norge, sec_inputs, telegram, universe, utland, xbrl_gjeld
from .http import hent

# Banker og forsikring: fri kontantstrøm gir ikke mening, så modellen kan ikke vurdere dem.
FINANS = {"Financials"}

SITE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "site")


def naa():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def avstand(kurs, kjopskurs):
    """Hvor mye kursen må falle (positiv) eller har falt under (negativ) verdien med sikkerhetsmargin."""
    if not kurs or not kjopskurs or kjopskurs <= 0:
        return None
    return kurs / kjopskurs - 1


LAGER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gjeld_10k.json")


def les_lager(forrige=None):
    """Gjeld og utlån til kunder fra årsrapportenes balanse: lageret i koden (2012-2026) pluss det som ble
    publisert sist (nye årsrapporter leses bare én gang)."""
    with open(LAGER, encoding="utf-8") as f:
        lager = json.load(f)
    if forrige:
        publisert = les_forrige(forrige.rsplit("/", 1)[0] + "/gjeld_10k.json" if "/" in forrige else None)
        for tk, rap in (publisert or {}).items():
            lager.setdefault(tk, {}).update(rap)
    return lager


def skill_ut_grafer(data, forrige=None):
    """Flytter tallene bak grafene ut av data.json, så forsiden ikke blir treg på mobil. Gir {ticker: historikk}.
    Selskaper uten nye tall (kurssjekk eller teknisk feil) beholder grafene fra forrige publisering."""
    ut = {}
    for r in data["selskaper"]:
        h = r.pop("historikk", None) or (forrige or {}).get(r["ticker"])
        if h:
            ut[r["ticker"]] = h
    return ut


def skriv_grafer(grafer, ut):
    """grafer.json leses av neste kjøring. Aksjesiden henter bare den lille filen for sin egen aksje."""
    mappe = os.path.join(ut, "grafer")
    os.makedirs(mappe, exist_ok=True)
    filer = {os.path.join(ut, "grafer.json"): grafer, **{os.path.join(mappe, f"{t}.json"): h for t, h in grafer.items()}}
    for sti, innhold in filer.items():
        with open(sti, "w", encoding="utf-8") as f:
            json.dump(innhold, f, separators=(",", ":"))


def vurder_selskap(s, rabatt, lager=None, valutakurser=None):
    norsk = s.get("norsk")   # årsrapporter fra Oslo Børs, se norge.py
    if s.get("utelatt") or norsk and norge.mangler(norsk):
        raise edgar.ManglerData(s["utelatt"] or norge.mangler(norsk))
    kurs, splitter, kurshist = kurser.yahoo_chart(s["ticker"], med_historikk=True)
    egne = s.get("egne")   # rapporterer ikke til SEC, se egne_regnskap.py
    if egne:
        lager, valutakurser = None, {egne["valuta"]: 1.0}   # aksjen handles i regnskapsvalutaen, så ingenting regnes om
    kursvaluta = egne["valuta"] if egne else norge.KURSVALUTA if norsk else "USD"
    if norsk:
        lager = None
    fakta = egne_regnskap.fakta(egne) if egne else norge.fakta(s) if norsk else egne_merkelapper.suppler(edgar.hent_fakta(s["cik"]), s["cik"])
    for alt in s.get("cik_alt") or []:   # nytt SEC-nummer etter omorganisering: historikken ligger under det gamle
        try:
            fakta = sec_inputs.slaa_sammen(fakta, edgar.hent_fakta(alt))
        except Exception as e:
            print(f"  {s['ticker']}: fikk ikke regnskap for gammelt SEC-nummer {alt} ({e})", file=sys.stderr)
    skip = bool(s.get("land")) and s["bransje"] in utland.SKIP
    valutakurs = 1.0
    if s.get("land"):
        tilpasset = utland.tilpass(fakta, s["aksjer_per_adr"], s["adr_dato"], splitter, {} if valutakurser is None else valutakurser, skip and not norsk,
                                   **({"til": kursvaluta} if norsk else {}))
        d = tilpasset and sec_inputs.inputs(*tilpasset[:2])
        if not d or len(d["years"]) < 6:   # før gjelden leses, så ikke mange filer hentes til ingen nytte
            raise edgar.ManglerData("trenger minst 6 hele år med regnskap")
        fakta, splitter, valuta, valutakurs = tilpasset
    rapporter = None
    if lager is not None:
        try:
            rapporter = xbrl_gjeld.oppdater(lager, s["ticker"], [s["cik"]] + list(s.get("cik_alt") or []), fakta)
        except Exception as e:
            print(f"  {s['ticker']}: fikk ikke lest gjelden i årsrapportene ({e})", file=sys.stderr)
        if s.get("land"):
            rapporter = utland.rapporter_i_dollar(rapporter or [], valutakurs)
    v = kvalitet.vurder(fakta, splitter, rabatt, sektor=s["sektor"], rapporter=rapporter, alltid_syklisk=skip,
                        skatt=utland.SOKKELSKATT if s["ticker"] in utland.NORSK_SOKKEL else None)
    if s.get("land") and v["fcf_per_aksje_siste"] is None:
        raise edgar.ManglerData("mangler kontantstrøm eller antall aksjer")
    if kurs and any(abs(v[f] or 0) > MAKS_PER_AKSJE * kurs for f in ("fcf_per_aksje_siste", "bok_per_aksje")):
        raise edgar.ManglerData("tallene per aksje passer ikke med kursen, trolig feil i aksjetallet hos SEC")
    if s.get("land") and (date.today() - date.fromisoformat(v["regnskap"])).days > 550:
        raise edgar.ManglerData(f"siste regnskap er gammelt ({v['regnskap']})")
    v["historikk"]["kurs"] = kurshist   # flyttes til egne filer i main, se skill_ut_grafer
    if not v["kvalitet"]:
        v.pop("scenarier")
    rad = {"ticker": s["ticker"], "navn": s["navn"], "sektor": s["sektor"],
           "sektor_no": bransjer.sektor_no(s["sektor"]), "bransje": bransjer.bransje_no(s.get("bransje")), "kurs": kurs, **v}
    if s.get("land"):
        rad.update(land=utland.LAND[s["land"]], skjema=s["skjema"], valuta=valuta, valutakurs=valutakurs,
                   merknad=utland.merknad(s, valuta, v["regnskap"]), **({"skip": True} if skip else {}))
    if egne:
        rad.update(merknad=egne_regnskap.merknad(s, v["regnskap"]), kursvaluta=egne["valuta"], rapporter_url=egne["rapporter_url"])
    if norsk:
        rad.update(merknad=norge.merknad(s, valuta, v["regnskap"]), kursvaluta=kursvaluta, rapporter_url=norge.NETTSIDE + s["newsweb"])
    rad["advarsler"] = advarsler(rad, v.get("vekst_hist"), v.get("vekst_naa"))
    if lager is not None and any(acc not in lager.get(s["ticker"], {}) for _, acc in xbrl_gjeld.siste_10k(fakta, 1)):
        rad["advarsler"].append("Balansen i siste årsrapport kunne ikke leses, så gjelden kan være for lav. Leses på nytt neste lørdag.")
    if s.get("skjema", "10-K") == "10-K" and (date.today() - date.fromisoformat(v["regnskap"])).days > 100:   # nytt kvartal burde vært med
        try:
            nyere = edgar.nyere_rapport(s["cik"], v["regnskap"])
        except Exception as e:
            nyere = None
            print(f"  {s['ticker']}: fikk ikke sjekket nyeste rapport ({e})", file=sys.stderr)
        if nyere:
            rad["advarsler"].append(f"Regnskapet er ikke det nyeste: rapporten per {nyere} er levert, men mangler i SECs datatjeneste. "
                                    f"Beregningen bygger på tall per {v['regnskap']}.")
    if s.get("advarsel"):
        rad["advarsler"].append(s["advarsel"])
    if egne and egne_regnskap.for_gammelt(v["regnskap"]):
        rad["advarsler"].append(f"Regnskapet er per {v['regnskap']}. Nyere tall er trolig publisert, men er ikke ført inn ennå.")
    if kurs and (v["fcf_per_aksje_siste"] or 0) > 0.5 * kurs:
        rad["advarsler"].append("Fri kontantstrøm per aksje er over halvparten av kursen. Det skyldes oftest høy gjeld, nye aksjer "
                                "eller feil i aksjetallet, så verdien er trolig for høy.")
    rente = next((x for x in reversed(v["historikk"]["rentedekning"]) if x), None)
    if s.get("land") and not norsk and v["gjeld_ek"] == 0 and rente is not None and 0 < rente < 30:
        rad["advarsler"].append("Selskapet betaler renter, men gjelden ble ikke funnet i tallene. Gjelden kan være for lav.")
    rad["kurs_mot_verdi"] = kurs / v["verdi"] if kurs and v["verdi"] and v["verdi"] > 0 else None
    rad["avstand"] = avstand(kurs, v["kjopskurs"]) if v["kvalitet"] else None
    if v["kvalitet"] and s.get("skjema", "10-K") == "10-K":   # selskaper med 20-F har ikke et helt år med innsidemeldinger hos SEC
        try:
            rad["innside"] = innside.innside(s["cik"])
        except Exception as e:
            print(f"  innsidehandel {s['ticker']}: {e}", file=sys.stderr)
    return rad


SYKLISKE = {"Energy", "Materials"}
# Så mye kontantstrøm eller egenkapital per aksje i forhold til kursen er ikke troverdig. McDonald's sto en gang med
# 147 millioner dollar per aksje fordi aksjeantallet var oppgitt i millioner.
MAKS_PER_AKSJE = 50


def bremset(rad, vekst_hist, vekst_naa):
    """Omsetningen siste 12 måneder vokser mye saktere enn fri kontantstrøm per aksje har gjort. Sier hvilken vekst
    beregnet verdi bruker, og hvorfor den er ulik begge tallene."""
    p, g = kvalitet._p, rad.get("vekst")
    oms = f"omsetningen økte {p(vekst_naa)}" if vekst_naa >= 0 else f"omsetningen falt {p(-vekst_naa)}"
    tekst = (f"Veksten har bremset: {oms} siste 12 måneder, mens fri kontantstrøm per aksje har vokst "
             f"{p(vekst_hist)} i året de siste 3 årene.")
    if g is None:
        return tekst
    if g <= 0 and vekst_naa < 0:
        hvorfor = ", fordi omsetningen falt"
    elif abs(g - vekst_naa) < 0.0005:
        hvorfor = ", det samme som omsetningsveksten"
    elif g >= kvalitet.modell.G_TAK - 0.0005:
        hvorfor = ", som er det høyeste modellen bruker"
    elif rad.get("vekst_lang") is not None and rad.get("vekst_lang_aar"):
        hvorfor = f". Den er lavere fordi veksten målt over {rad['vekst_lang_aar']} år var {p(rad['vekst_lang'])} i året"
    else:
        tak = vekst_tak(rad, vekst_naa)
        hvorfor = (f". Veksten over lengre tid kan ikke måles, for det trengs minst 6 år med fri kontantstrøm. "
                   f"Da brukes bare de siste 3 årene, med tak på {p(tak)}")
    return f"{tekst} Beregnet verdi bruker {'0 %' if g == 0 else p(g)} vekst i året{hvorfor}."


def vekst_tak(rad, vekst_naa):
    """Taket på historisk vekst: 15 %, eller 10 % (5 % etter et hopp i omsetningen) når lang vekst ikke kan måles."""
    if rad.get("vekst_lang") is not None:
        return kvalitet.modell.G_TAK
    hopp = vekst_naa is not None and vekst_naa > kvalitet.HOPP_OMSETNING
    return kvalitet.modell.G_TAK_KORT_HOPP if hopp else kvalitet.modell.G_TAK_KORT


def begrenset(rad, vekst_hist, vekst_naa):
    """Varsel når historisk vekst er over taket. Tom tekst ellers (ikke «15 % er begrenset til 15 %»)."""
    tak = vekst_tak(rad, vekst_naa)
    if vekst_hist is None or vekst_hist < tak + 0.005:
        return ""
    grunn = "" if tak == kvalitet.modell.G_TAK else ", fordi veksten over lengre tid ikke kan måles"
    return (f"Historisk vekst {kvalitet._p(vekst_hist)} i året er begrenset til {kvalitet._p(tak)}{grunn}. "
            "Sjekk om veksten er varig eller bare en oppgang etter et dårlig år.")


def advarsler(rad, vekst_hist, vekst_naa=None):
    """Endrer ikke reglene, men peker på når verdien kan være for høy (typisk sykliske toppår)."""
    ut = []
    p, lang = kvalitet._p, rad.get("vekst_lang")
    bruker = f"Beregnet verdi bruker {p(rad['vekst'])} vekst i året." if rad.get("vekst") is not None else ""
    if vekst_naa is not None and vekst_hist is not None and vekst_naa < vekst_hist - 0.05:
        ut.append(bremset(rad, vekst_hist, vekst_naa))
    if vekst_hist is not None and lang is not None and vekst_hist > 0 and min(vekst_hist, kvalitet.modell.G_TAK) > max(lang, 0) + 0.05:
        ut.append(f"Uvanlig høy vekst de siste årene: fri kontantstrøm per aksje vokste {p(vekst_hist)} i året siste 3 år mot de 3 før, "
                  f"men {p(lang)} i året målt over {rad['vekst_lang_aar']} år. {bruker}".rstrip())
    elif begrenset(rad, vekst_hist, vekst_naa):
        ut.append(begrenset(rad, vekst_hist, vekst_naa))
    if vekst_naa is not None and vekst_naa > kvalitet.HOPP_OMSETNING:
        ut.append(f"Omsetningen økte {kvalitet._p(vekst_naa)} siste 12 måneder. Så sterk vekst kan skyldes et oppkjøp. "
                  "Da kan fri kontantstrøm per aksje, og dermed verdien, være for høy.")
    if rad.get("skip"):
        ut.append("Skipsfart er syklisk: fraktratene svinger mye, og gode år kan gi for høy verdi.")
    elif rad["sektor"] in SYKLISKE:
        ut.append("Syklisk bransje: inntjeningen svinger med råvarepriser, og gode år kan gi for høy verdi.")
    return ut


def full(a, forrige=None):
    sp500 = universe.sp500()
    selskaper = list(sp500)
    med = {c for s in selskaper for c in [s.get("cik"), *(s.get("cik_alt") or [])]}
    selskaper += utland.selskaper(utelat=med)
    med |= {s.get("cik") for s in selskaper}
    tickere = {s["ticker"] for s in selskaper}
    usa = [s for s in universe.usa(utelat=med) if s["ticker"] not in tickere]
    tabeller = indekser.hent_tabeller()
    indekser.gics(usa, tabeller)   # samme sektorer som i S&P 500 for selskapene i S&P 400
    selskaper += usa + egne_regnskap.selskaper() + norge.selskaper()
    alle = list(selskaper)   # til indeksene, også i prøvekjøringer med --tickers
    valutakurser = {}
    if a.tickers:
        valgt = {t.strip().upper() for t in a.tickers.split(",")}
        selskaper = [s for s in selskaper if s["ticker"] in valgt]
    if a.maks:
        selskaper = selskaper[:a.maks]
    gamle = {r["ticker"]: r for r in (forrige or {}).get("selskaper", [])}
    rader, feil, tekniske = [], [], 0
    for i, s in enumerate(selskaper, 1):
        if s["sektor"] in FINANS:
            feil.append({"ticker": s["ticker"], "navn": s["navn"],
                         "grunn": "bank/finans: modellen bygger på fri kontantstrøm, som ikke passer for finansselskaper"})
            continue
        try:
            r = vurder_selskap(s, a.rabatt, getattr(a, "lager", None), valutakurser)
            rader.append(r)
            print(f"[{i}/{len(selskaper)}] {s['ticker']}: {r['antall_ok']}/6"
                  + (f" KVALITET kurs {r['kurs']:.2f} verdi med margin {r['kjopskurs']:.2f}" if r["kvalitet"] and r["kjopskurs"] else ""),
                  file=sys.stderr)
        except edgar.ManglerData as e:   # varig grunn, f.eks. for få år med regnskap
            feil.append({"ticker": s["ticker"], "navn": s["navn"], "grunn": str(e)})
            print(f"[{i}/{len(selskaper)}] {s['ticker']}: hoppet over ({e})", file=sys.stderr)
        except Exception as e:   # teknisk feil (nettverk, SEC, Yahoo): behold forrige tall, så selskapet ikke forsvinner
            tekniske += 1
            if s["ticker"] in gamle:
                rader.append(behold(gamle[s["ticker"]], forrige.get("screenet")))
            else:
                feil.append({"ticker": s["ticker"], "navn": s["navn"], "grunn": str(e)})
            print(f"[{i}/{len(selskaper)}] {s['ticker']}: hoppet over ({e})", file=sys.stderr)
        time.sleep(0.15)  # SEC tillater maks 10 forespørsler i sekundet
    vurdert = sum(1 for s in selskaper if s["sektor"] not in FINANS)
    if tekniske > MAKS_FEIL * vurdert:   # siden beholder da forrige resultat, og GitHub melder fra om feilen
        sys.exit(f"For mange tekniske feil ({tekniske} av {vurdert}), sjekk datakildene. Siden er ikke oppdatert.")
    data = {"screenet": naa(), "kurser_oppdatert": naa(), "univers": UNIVERS,
            "antall": len(selskaper), "selskaper": rader, "hoppet_over": feil}
    hjem = utland.hjemland()
    kanadiske = {s["ticker"] for s in alle if s.get("land") == "CA" or hjem.get(s.get("cik")) == "CA"}
    merk_indekser(data, sp500, indekser.medlemmer(alle, sp500, kanadiske, forrige, tabeller), hjem)
    borsverdi(rader, valutakurser)
    return data


def merk_indekser(data, sp500, medlemmer, hjem):
    """Skriver indeksene hvert selskap er med i ("indekser"), så nettsiden kan vise hver indeks som et valg ved siden av
    landene. `medlemmer` er {indeks: tickere} i rekkefølgen på nettsiden, `hjem` er utland.hjemland().
    Selskaper i S&P 500 med hovedkontor i Europa eller Canada (f.eks. Accenture i Irland) står også i europa.csv eller
    kanada.csv. De verdsettes som amerikanske selskaper, men får landet derfra, så de står under landet sitt i landvalget."""
    data["indekser"] = list(medlemmer)
    per = {s["ticker"]: s for s in sp500}
    for r in data["selskaper"]:
        r.pop("sp500", None)   # merket fra før indeksene kom
        r.pop("indekser", None)
        inn = [n for n, tickere in medlemmer.items() if r["ticker"] in tickere]
        if inn:
            r["indekser"] = inn
        s = per.get(r["ticker"])
        kode = s and next((hjem[c] for c in [s.get("cik"), *(s.get("cik_alt") or [])] if c in hjem), None)
        if kode:
            r["land"] = utland.LAND[kode]


UNIVERS = ("Amerikanske selskaper med over 1 mrd. dollar i fri flyt og alle i S&P 500, kanadiske og europeiske selskaper "
           "som rapporterer til SEC, og selskaper på Oslo Børs")
MAKS_FEIL = 0.25   # over denne andelen feil publiseres ingenting


def behold(rad, screenet):
    """Raden fra forrige gjennomgang, merket med hvor gammel den er."""
    rad = json.loads(json.dumps(rad))
    rad.setdefault("regnskap_lest", (screenet or "")[:10] or None)
    rad["advarsler"] = [x for x in rad.get("advarsler") or [] if not x.startswith("Siste gjennomgang feilet")]
    rad["advarsler"].append(f"Siste gjennomgang feilet for dette selskapet. Tallene er fra {rad['regnskap_lest'] or 'forrige gjennomgang'}.")
    return rad


def skaler(r, f):
    """Ganger alle beløp per aksje med f (splitt eller ny valutakurs)."""
    for felt in ("verdi", "kjopskurs", "verdi_hist", "verdi_naa", "fcf_per_aksje", "fcf_per_aksje_siste", "graham_tall",
                 "eps", "bok_per_aksje"):
        if r.get(felt) is not None:
            r[felt] *= f
    for sc in r.get("scenarier") or []:
        if sc.get("verdi") is not None:
            sc["verdi"] *= f


def ny_valutakurs(alle):
    """Kursen i USA følger valutaen hver dag, så verdien i dollar må gjøre det samme."""
    lager = {}
    for r in alle:
        if r.get("valuta", "USD") == r.get("kursvaluta", "USD"):   # kurs og regnskap i samme valuta
            continue
        try:
            ny = utland.kurs_i_dollar(r["valuta"], lager, r.get("kursvaluta", "USD"))
        except Exception as e:
            print(f"  valutakurs {r['valuta']}: {e}", file=sys.stderr)
            continue
        skaler(r, ny / r["valutakurs"])
        r["valutakurs"] = ny


def borsverdi(alle, lager=None):
    """Børsverdien i dollar: kurs ganger antall aksjer (lagret i millioner, som i regnskapstallene), regnet om fra kursvalutaen (kroner på Oslo Børs).
    Nettsiden bruker den til høyden på spissene i Cyberpunk-temaet. Rader uten antall aksjer (fra før feltet kom) får ingen."""
    lager = {} if lager is None else lager
    for r in alle:
        r.pop("borsverdi", None)
        if not (r.get("aksjer") or 0) > 0 or not (r.get("kurs") or 0) > 0:
            continue
        try:
            r["borsverdi"] = r["kurs"] * r["aksjer"] * 1e6 * utland.kurs_i_dollar(r.get("kursvaluta", "USD"), lager)
        except Exception as e:
            print(f"  børsverdi {r['ticker']}: {e}", file=sys.stderr)


def kursoppdatering(data):
    alle = data["selskaper"]
    data["univers"] = UNIVERS
    for r in alle:   # tekstene kan ha endret seg siden forrige gjennomgang av regnskapene
        ny = []
        for a in r.get("advarsler") or []:
            if a.startswith("Veksten har bremset") and r.get("vekst_hist") is not None and r.get("vekst_naa") is not None:
                a = bremset(r, r["vekst_hist"], r["vekst_naa"])
            elif a.startswith("Historisk vekst ") and "begrenset til" in a:
                a = begrenset(r, r.get("vekst_hist"), r.get("vekst_naa"))
            if a:
                ny.append(a)
        r["advarsler"] = ny
    ny_valutakurs(alle)
    splitter = {}
    priser = kurser.kurser([r["ticker"] for r in alle], splitter)
    if len(priser) < (1 - MAKS_FEIL) * len(alle):   # ellers ville gamle kurser stått med dagens dato
        sys.exit(f"Fikk bare {len(priser)} av {len(alle)} kurser, sjekk datakildene. Siden er ikke oppdatert.")
    for r in alle:
        screenet = r.get("regnskap_lest") or (data.get("screenet") or "")[:10]
        # En aksjesplitt etter siste regnskapsgjennomgang gjør kursen lavere uten at verdien har endret seg.
        # Juster verdien med en gang, ellers ser aksjen feilaktig billig ut fram til lørdag.
        nye = [(d, f) for d, f in splitter.get(r["ticker"], []) if d.isoformat() > screenet and sec_inputs.ryddig_forhold(f)]
        for d, f in nye:
            if d.isoformat() in r.get("splitt_justert", []):
                continue
            skaler(r, 1 / f)
            if r.get("aksjer"):
                r["aksjer"] *= f
            r.setdefault("splitt_justert", []).append(d.isoformat())
            r.setdefault("advarsler", []).append(
                f"Aksjen ble splittet {f:g}:1 den {d.isoformat()}. Verdien er justert. "
                "Grafene oppdateres ved neste fulle gjennomgang (lørdag).")
        if r["ticker"] in priser:
            r["kurs"] = priser[r["ticker"]]
            r["avstand"] = avstand(r["kurs"], r.get("kjopskurs")) if r["kvalitet"] else None
            r.pop("kurs_mangler_siden", None)
            r["kurs_mot_verdi"] = r["kurs"] / r["verdi"] if r.get("verdi") and r["verdi"] > 0 else None
        else:   # kursen er fra en tidligere dag, siden viser det
            r.setdefault("kurs_mangler_siden", (data.get("kurser_oppdatert") or "")[:10])
    borsverdi(alle)
    data["kurser_oppdatert"] = naa()
    return data


def fyll_bransje(data, liste=None):
    """Norsk sektor og bransje på rader fra en eldre screening (kursmodus), uten å lese regnskapene på nytt."""
    if liste is None and any(not r.get("bransje") for r in data["selskaper"]):
        try:
            liste = universe.sp500()
        except Exception as e:
            print(f"Fikk ikke bransjelisten ({e})", file=sys.stderr)
    per = {s["ticker"]: s for s in liste or []}
    for r in data["selskaper"]:
        r["sektor_no"] = bransjer.sektor_no(r.get("sektor"))
        if not r.get("bransje") and r["ticker"] in per:
            r["bransje"] = bransjer.bransje_no(per[r["ticker"]].get("bransje"))


def margin(data):
    """Sikkerhetsmarginen som tekst, f.eks. «20 %»."""
    return f"{(data.get('krav') or {}).get('rabatt', kvalitet.RABATT) * 100:.3g} %".replace(".", ",")


def under_kjopskurs(data):
    return {r["ticker"] for r in data.get("selskaper", [])
            if r.get("kvalitet") and r.get("avstand") is not None and r["avstand"] <= 0}


NY_DAGER = 7   # så lenge viser nettsiden «Ny»


def verdi_lang(r):
    """Beregnet verdi i fanen «10 år»: samme vekst, avkastningskrav og evig vekst, men veksten varer i 10 år.
    Nettsiden regner den selv (site/egne.js), så den lagres ikke. Her trengs den bare til merket «Ny»."""
    if not (r.get("verdi") or 0) > 0:
        return None
    return kvalitet.verdi_med_vekst(r.get("fcf_per_aksje"), r.get("vekst") or 0, r.get("krav"),
                                    r.get("evig_vekst", kvalitet.modell.G_EVIG), aar=kvalitet.VEKST_AAR_LANG)


def lister(r):
    """Fanene på nettsiden selskapet er med i: alle selskaper, kvalitetsaksjer og under verdien med margin,
    både med 5 års vekst («kjop») og med 10 års vekst («kjop10»). De to første er like med 5 og 10 års vekst."""
    ut = {"alle"}
    if r.get("kvalitet"):
        ut.add("liste")
    if (r.get("verdi") or 0) > 0 and r.get("kurs") and r["kurs"] <= (r.get("kjopskurs") or 0):
        ut.add("kjop")
    lang = verdi_lang(r)
    if lang and r.get("kurs") and r.get("kjopskurs") and r["kurs"] <= lang * r["kjopskurs"] / r["verdi"]:
        ut.add("kjop10")
    return ut


def merk_nye(data, forrige, i_dag=None):
    """Setter r["ny"] = {fane: dato} for selskaper som er kommet inn i en fane de siste 7 dagene."""
    if not (forrige or {}).get("selskaper"):   # første kjøring: ingenting å sammenligne med
        return
    i_dag = i_dag or datetime.now(timezone.utc).date()
    grense = (i_dag - timedelta(days=NY_DAGER)).isoformat()
    gamle = {r["ticker"]: r for r in forrige["selskaper"]}
    for r in data["selskaper"]:
        gammel = gamle.get(r["ticker"])
        var_med, datoer = (lister(gammel), gammel.get("ny") or {}) if gammel else (set(), {})
        ny = {f: datoer.get(f) if f in var_med else i_dag.isoformat() for f in sorted(lister(r))}
        ny = {f: d for f, d in ny.items() if d and d > grense}
        r.pop("ny", None)
        if ny:
            r["ny"] = ny


def varsel(data, forrige):
    """Kvalitetsaksjer som har kommet under verdien med margin siden forrige kjøring. Selskaper som er nye i screeneren
    (f.eks. når listene utvides), varsles ikke: de har ikke falt, de er bare tatt med."""
    før = None if forrige is None else {r["ticker"] for r in forrige.get("selskaper", [])}
    nye = sorted(t for t in under_kjopskurs(data) - under_kjopskurs(forrige or {}) if før is None or t in før)
    if not nye:
        return None
    per = {r["ticker"]: r for r in data["selskaper"]}
    linjer = [f"<b>Kursvarsel: kvalitetsaksje under verdi med {margin(data)} margin</b>", ""]
    for t in nye:
        r = per[t]
        linjer.append(f"<b>{t}</b> {html.escape(r['navn'])}\n"
                      f"Kurs {r['kurs']:.2f} · verdi {r['verdi']:.2f} · verdi, {margin(data)} margin: {r['kjopskurs']:.2f}\n"
                      f"Kursen er {1 - r['kurs'] / r['verdi']:.0%} lavere enn beregnet verdi (siste regnskap {r['regnskap']})\n")
    linjer.append("Sjekk først hvorfor kursen har falt. Et fall kan bety at selskapet er blitt dårligere. "
                  "En kritisk makrovurdering bør gjøres før kjøp.")
    if os.environ.get("SIDE_URL"):
        linjer.append(os.environ["SIDE_URL"])
    return "\n".join(linjer)


def maanedsplan(data):
    """Påminnelse den første i måneden: hvilke kvalitetsaksjer har kurs under verdien med sikkerhetsmargin, altså verdt månedens kjøp."""
    under = sorted((r for r in data["selskaper"] if r.get("kvalitet") and r.get("avstand") is not None
                    and r["avstand"] <= 0), key=lambda r: r["avstand"])
    linjer = ["<b>Månedens kjøpsplan</b>", ""]
    if not under:
        linjer.append(f"Ingen kvalitetsaksjer har kurs under verdien med {margin(data)} margin nå. Månedsbeløpet kan stå i et likviditetsfond til neste måned.")
    else:
        linjer.append(f"Disse kvalitetsaksjene har kurs under verdien med {margin(data)} margin denne måneden:")
        for r in under[:15]:
            linjer.append(f"• <b>{r['ticker']}</b> {html.escape(r['navn'])}: kurs {r['kurs']:.2f} · "
                          f"verdi, {margin(data)} margin: {r['kjopskurs']:.2f} (kursen er {1 - r['kurs'] / r['verdi']:.0%} lavere enn beregnet verdi)")
        linjer.append("\nEn måned uten kjøp fordi kursen er for høy betyr at pengene står og kan brukes neste gang.")
    if os.environ.get("SIDE_URL"):
        linjer.append(os.environ["SIDE_URL"])
    return "\n".join(linjer)


def les_forrige(kilde):
    if not kilde:
        return None
    try:
        if kilde.startswith("http"):
            # Unik adresse forbi GitHub Pages-hurtigbufferen (10 min), ellers kan en kurssjekk rett etter
            # en full gjennomgang lese gamle tall og skrive dem tilbake.
            skille = "&" if "?" in kilde else "?"
            return json.loads(hent(f"{kilde}{skille}v={int(time.time())}", forsok=2, timeout=30))
        with open(kilde, encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"Fant ikke forrige data ({kilde}): {e}", file=sys.stderr)
        return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("modus", choices=["full", "kurser"])
    ap.add_argument("--forrige", default=os.environ.get("FORRIGE_DATA"),
                    help="forrige data.json (fil eller URL), brukes for kursmodus og for å se hva som er nytt")
    ap.add_argument("--tickers"); ap.add_argument("--maks", type=int)
    ap.add_argument("--ut", default="_site")
    ap.add_argument("--ingen-telegram", action="store_true")
    ap.add_argument("--maanedsplan", action="store_true", help="send også månedens kjøpsplan på Telegram")
    ap.add_argument("--rabatt", type=float, default=float(os.environ.get("RABATT") or kvalitet.RABATT),
                    help="sikkerhetsmargin under verdien før kjøp (standard 0.20 = 20 %%)")
    a = ap.parse_args(argv)

    forrige = les_forrige(a.forrige)
    a.lager = les_lager(a.forrige)
    if a.modus == "kurser" and not forrige:
        print("Ingen tidligere screening funnet, kjører full screening i stedet.", file=sys.stderr)
        a.modus = "full"
    if a.modus == "full":
        data = full(a, forrige)
    else:
        data = kursoppdatering(json.loads(json.dumps(forrige)))   # indeksene står fra lørdagens gjennomgang
        fyll_bransje(data)
    merk_nye(data, forrige)
    gamle_grafer = les_forrige(a.forrige.rsplit("/", 1)[0] + "/grafer.json") if a.forrige and "/" in a.forrige else None
    grafer = skill_ut_grafer(data, gamle_grafer)
    if a.modus == "kurser" and not grafer:   # ellers ville grafene vært borte til neste lørdag
        sys.exit("Fikk ikke lest grafene fra forrige publisering. Siden er ikke oppdatert.")
    data["krav"] = {"rabatt": a.rabatt, "avkastningskrav": kvalitet.modell.R_KRAV,
                    "nivaaer": {"svært trygg": kvalitet.KRAV_TRYGG, "vanlig": kvalitet.KRAV_VANLIG,
                                "gjeldstung": kvalitet.KRAV_GJELD, "syklisk": kvalitet.KRAV_SYKLISK},
                    "evig_vekst": kvalitet.modell.G_EVIG, "maks_vekst": kvalitet.modell.G_TAK}


    os.makedirs(a.ut, exist_ok=True)
    for navn in os.listdir(SITE):
        shutil.copy(os.path.join(SITE, navn), a.ut)
    tekster = os.path.join(os.path.dirname(SITE), "tekster")
    if os.path.isdir(tekster):
        shutil.copytree(tekster, os.path.join(a.ut, "tekster"), dirs_exist_ok=True)
    with open(os.path.join(a.ut, "data.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    skriv_grafer(grafer, a.ut)
    with open(os.path.join(a.ut, "gjeld_10k.json"), "w", encoding="utf-8") as f:
        json.dump(a.lager, f, separators=(",", ":"), sort_keys=True)

    kv = [r for r in data["selskaper"] if r["kvalitet"]]
    print(f"{len(kv)} kvalitetsaksjer av {len(data['selskaper'])}, "
          f"{len(under_kjopskurs(data))} under verdien med sikkerhetsmargin", file=sys.stderr)
    meldinger = [varsel(data, forrige)]
    if a.maanedsplan:
        meldinger.append(maanedsplan(data))
    for tekst in filter(None, meldinger):
        print(tekst) if a.ingen_telegram else telegram.send(tekst)


if __name__ == "__main__":
    main()
