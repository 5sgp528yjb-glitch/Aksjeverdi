"""Norske selskaper på Oslo Børs som ikke rapporterer til SEC.

Regnskapene kommer fra årsrapportene i det felles europeiske formatet ESEF, som selskapene leverer på NewsWeb (Oslo Børs).
Hver rapport har tall for to år, så fem rapporter gir de seks årene modellen krever. Tre filer:
  norge.csv           selskapene. Står det noe i «utelatt», regnes ikke selskapet på, og grunnen vises. «advarsel» vises på aksjesiden.
  norge_regnskap.csv  tallene modellen trenger, i millioner, én rad per år. Lages av programmet. Rapportene lagres ikke.
  norge_noter.csv     tall hentet for hånd fra notene i årsrapportene, med kilde. De går foran tallene i norge_regnskap.csv.

Oppdatere (én gang i året, i mai):
  python -m aksjeverdi.norge                     # alle selskapene, bare nye årsrapporter lastes ned
  python -m aksjeverdi.norge --tickers BOUV.OL
Kontantstrømmen og balansen leses linje for linje, og hver sum kontrolleres. Kjøringen skriver ut det som ikke stemmer, linjer
den ikke kjenner igjen, og avvik fra Yahoo. Alt må forklares eller rettes i norge_noter.csv før filene legges inn.

Hendelser etter årsskiftet (hver måned):
  python -m aksjeverdi.norge --meldinger 2026-12-26   # børsmeldinger fra datoen om nye aksjer, fusjoner, oppkjøp, salg og bud
  python -m aksjeverdi.norge --melding 678901         # teksten i én melding
Nye aksjer, fusjoner og salg er ikke med i årstallene. Det som kan gjøre verdien misvisende, skrives i «advarsel» eller «utelatt».

Kurs og verdi er i kroner. Regnskap i euro, dollar eller danske kroner regnes om med dagens kurs for alle år.
"""
import argparse, csv, html, io, json, os, re, sys, time, zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from . import esef, kurser, utland
from .http import hent

MAPPE = os.path.dirname(os.path.abspath(__file__))
LISTE, TALL, NOTER = (os.path.join(MAPPE, f) for f in ("norge.csv", "norge_regnskap.csv", "norge_noter.csv"))
KILDE, NETTSIDE = "https://api3.oslo.oslobors.no", "https://newsweb.oslobors.no/search?category=1001&fromDate=2022-01-01&toDate=&issuer="
SKJEMA, KURSVALUTA = "ESEF", "NOK"
UTLAND = {"BAKKA.OL": "FO", "SUBC.OL": "LU"}   # utenlandske selskaper på Oslo Børs
HODER = {"User-Agent": "aksjeverdi-screener"}   # ikke SEC_USER_AGENT, som inneholder navn og e-post

# Feltene i norge_regnskap.csv og us-gaap-merkelappen modellen leser dem fra
FLYT = {"omsetning": "Revenues", "driftsresultat": "OperatingIncomeLoss", "skatt": "IncomeTaxExpenseBenefit", "nettoresultat": "NetIncomeLoss",
        "avskrivninger": "DepreciationDepletionAndAmortization", "rente": "InterestExpense",
        "investeringer": "PaymentsToAcquirePropertyPlantAndEquipment", "opsjoner": "ShareBasedCompensation", "utbytte": "PaymentsOfDividends"}
BALANSE = {"egenkapital": "StockholdersEquity", "kontanter": "CashAndCashEquivalentsAtCarryingValue", "gjeld": "DebtLongtermAndShorttermCombinedAmount"}
DRIFT, AKSJER = "NetCashProvidedByUsedInOperatingActivities", "WeightedAverageNumberOfDilutedSharesOutstanding"
# Trekkes fra kontantstrømmen: avdrag på leie og renter som er ført som finansiering, og utbytte til minoritetseiere i datterselskaper
FRADRAG = ("leie", "rente_finans", "minoritet")
FELT = ["drift", *FRADRAG, *FLYT, "avviklet", "aksjer", *BALANSE]
KREVES = ["drift", "investeringer", "aksjer", "omsetning", "driftsresultat", "nettoresultat", *BALANSE]


# --- Selskapene ---

def liste():
    with open(LISTE, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def _csv(fil):
    if not os.path.exists(fil):
        return []
    with open(fil, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def les(noter=True):
    """{ticker: {årsslutt: rad}} med beløp i millioner. Tall fra norge_noter.csv går foran når `noter` er med."""
    ut = defaultdict(dict)
    for r in _csv(TALL):
        ut[r["ticker"]][r["slutt"]] = {**r, **{f: float(r[f]) if r[f] else None for f in FELT}}
    for n in _csv(NOTER) if noter else []:
        rad = next((r for slutt, r in ut[n["ticker"]].items() if slutt[:4] == n["år"]), None)
        if rad:
            rad[n["felt"]] = float(n["verdi"])
    return {t: samme_valuta(rader) for t, rader in ut.items() if rader} if noter else dict(ut)


def glemte_noter():
    """Felt som ble hentet fra notene året før, men ikke for det siste året. Uten dem ville leiegjeld telle som gjeld og aksjetallet bli unøyaktig."""
    siste, har = {}, {(n["ticker"], n["felt"], n["år"]) for n in _csv(NOTER)}
    for r in _csv(TALL):
        siste[r["ticker"]] = max(siste.get(r["ticker"], 0), int(r["slutt"][:4]))
    return [f"{t}: {f} for {aar} må hentes fra notene i årsrapporten" for t, aar in sorted(siste.items())
            for f in ("leie", "aksjer", "gjeld", "driftsresultat", "opsjoner") if (t, f, str(aar - 1)) in har and (t, f, str(aar)) not in har]


def samme_valuta(rader):
    """Har selskapet byttet regnskapsvaluta, regnes de eldste årene om: resultat og kontantstrøm med snittkursen for året og balansen
    med kursen ved årsslutt. Kursene står i norge_noter.csv."""
    siste = rader[max(rader)]["valuta"]
    rader = {slutt: r for slutt, r in rader.items() if r["valuta"] == siste or "snittkurs" in r}
    for r in rader.values():
        if r["valuta"] != siste:
            for f in FELT:
                if r[f] is not None and f != "aksjer":
                    r[f] /= r["sluttkurs" if f in BALANSE else "snittkurs"]
            r["valuta"] = siste
    return rader


def selskaper():
    """Selskapene på samme form som utland.europa(). De som er utelatt, er med, så grunnen kan vises."""
    tall = les()
    return [{**r, "cik": None, "cik_alt": [], "land": UTLAND.get(r["ticker"], "NO"), "skjema": SKJEMA, "aksjer_per_adr": 1.0, "adr_dato": "2000-01-01",
             "norsk": tall.get(r["ticker"])} for r in liste() if r["utelatt"] or r["ticker"] in tall]


def fakta(s):
    """Tallene på samme form som SECs companyfacts."""
    g = defaultdict(lambda: {"units": defaultdict(list)})
    for slutt, r in s["norsk"].items():
        forrige = date.fromisoformat(slutt)
        felles = {"end": slutt, "filed": r["levert"], "form": "10-K", "accn": r["kilde"]}
        aar = {**felles, "start": (forrige.replace(year=forrige.year - 1) + timedelta(days=1)).isoformat()}
        drift = r["drift"] and r["drift"] - sum(r[f] or 0 for f in FRADRAG)
        r = {**r, "rente": r["rente_finans"] if r["rente"] is None else r["rente"]}
        investert = r["investeringer"]
        if s["bransje"] in utland.SKIP:   # skip må erstattes. Leide skip er ikke med, for leien er allerede trukket fra
            investert = max(investert, r["avskrivninger"] - (r["leie"] or 0))
        for merke, verdi, enhet in [(DRIFT, drift, r["valuta"]), (AKSJER, r["aksjer"], "shares")] + [
                (m, investert if f == "investeringer" else r[f], r["valuta"]) for f, m in FLYT.items()]:
            if verdi is not None:
                g[merke]["units"][enhet].append({**aar, "val": verdi * 1e6})
        for f, m in BALANSE.items():
            if r[f] is not None:
                g[m]["units"][r["valuta"]].append({**felles, "val": r[f] * 1e6})
    return {"entityName": s["navn"], "facts": {"us-gaap": g}}


def mangler(rader):
    """Hvorfor tallene ikke kan brukes, eller None. Uten investeringer ville modellen regnet dem som null og gitt for høy verdi."""
    if len(rader or {}) < 6:
        return f"trenger minst 6 hele år med regnskap, har {len(rader or {})}"
    for f in KREVES:
        aar = [slutt[:4] for slutt in sorted(rader, reverse=True)[:6] if rader[slutt][f] is None]
        if aar:
            return f"mangler {f} for {', '.join(aar)}"


def merknad(s, valuta, regnskap):
    siste = s["norsk"][max(s["norsk"])]
    deler = ["Tallene er hentet fra årsrapportene i det europeiske formatet ESEF, levert på NewsWeb (Oslo Børs).",
             f"Bare årstall er med, siste regnskap er per {regnskap}. Nyere kvartalstall er ikke med.",
             "Kurs og verdi er i norske kroner per aksje."]
    if valuta != KURSVALUTA:
        deler.append(f"Regnskapet er i {valuta} og regnet om med dagens kurs, så beregnet verdi endrer seg også med valutakursen.")
    if siste["minoritet"]:
        deler.append("Utbytte til minoritetseiere i datterselskaper er trukket fra kontantstrømmen.")
    if s["bransje"] in utland.SKIP:
        deler.append("Investeringene er satt minst like høye som avskrivningene på egne skip, fordi skip må erstattes.")
    if s["ticker"] in utland.NORSK_SOKKEL:
        deler.append(utland.SKATT_TEKST)
    deler.append("Modellen er bare testet på S&P 500, og avkastningskravet og den evige veksten er satt etter amerikanske forhold.")
    return " ".join(deler)


# --- Fra årsrapport til tall ---

MERKELAPPER = {   # den første som finnes, brukes
    "omsetning": ["Revenue", "RevenueAndOperatingIncome", "RevenueFromContractsWithCustomers", "RevenueFromSaleOfOilAndGasProducts"],
    "driftsresultat": ["ProfitLossFromOperatingActivities", "EarningsBeforeInterestAndTax", "EarningsBeforeFinancialItemsAndTax",
                       "ProfitLossFromOperatingActivitiesIncludingShareOfProfitFromAssociatesAndJointVentures"],
    "skatt": ["IncomeTaxExpenseContinuingOperations"],
    "nettoresultat": ["ProfitLossAttributableToOwnersOfParent", "ProfitLossAttributableToOrdinaryEquityHoldersOfParentEntity"],
    "avskrivninger": ["DepreciationAndAmortisationExpense", "AdjustmentsForDepreciationAndAmortisationExpense",
                      "DepreciationAmortisationAndImpairmentLossReversalOfImpairmentLossRecognisedInProfitOrLoss",
                      "AdjustmentsForDepreciationAndAmortisationExpenseAndImpairmentLossReversalOfImpairmentLossRecognisedInProfitOrLoss",
                      "DepreciationExpense", "AdjustmentsForDepreciationExpense"],
    "rente": ["InterestExpense", "InterestExpenseOnBorrowings", "FinanceCosts", "InterestPaidClassifiedAsOperatingActivities"],
    "opsjoner": ["AdjustmentsForSharebasedPayments", "ExpenseFromSharebasedPaymentTransactionsWithEmployees", "OptionCostsShareBasedPayment",
                 "CostOfShareBasedOptionPlan", "IncreaseDecreaseThroughSharebasedPaymentTransactions"],
    "avviklet": ["ProfitLossFromDiscontinuedOperations"], "aksjer": ["AdjustedWeightedAverageShares", "WeightedAverageShares"]}
PER_AKSJE = ["DilutedEarningsLossPerShare", "BasicAndDilutedEarningsLossPerShare", "BasicEarningsLossPerShare"]
OPERATIV, RESERVE = "CashFlowsFromUsedInOperatingActivities", "CashFlowsFromUsedInOperations"
INVESTERING, FINANSIERING, VIDERE = "CashFlowsFromUsedInInvestingActivities", "CashFlowsFromUsedInFinancingActivities", "ContinuingOperations"
ENDRING = ["IncreaseDecreaseInCashAndCashEquivalentsBeforeEffectOfExchangeRateChanges", "IncreaseDecreaseInCashAndCashEquivalents"]
VALUTAEFFEKT = ["EffectOfExchangeRateChangesOnCashAndCashEquivalents", "IncreaseDecreaseInCashAndCashEquivalentsDiscontinuedOperations"]

# Hva linjene i kontantstrømmen og balansen er, ut fra merkelappene: (ja, nei). Egne merkelapper er på engelsk i alle rapportene.
LINJER = {f: tuple(re.compile(x, re.I) for x in m) for f, m in {
    "investeringer": (r"PropertyPlant|PlantAndEquipment|IntangibleAsset|IntangibleAndTangible|DevelopmentProject|ExplorationAndEvaluation|Decommis|DryDock|"
                      r"PurchaseOfShips|ConstructionInProgress|Newbuild|MultiClientLibrary|PrepaymentsForAircraft|CapitalisedInternal|CostsToObtainOrFulfil|"
                      r"VariationOf(Replacement|Expansion)",
                      r"^(Proceeds(?!FromSalesOfPropertyPlantAndEquipmentPurchase)|Sales?Of|Reclassified|CashReceipts|Adjustments|CashFlowsFromLosing)"),
    "rente_finans": (r"Interest(?!s|Bearing|RateSwap)|FinanceCosts|FinancialExpenses|HybridCapitalOwners",
                     r"Received|Proceeds|OtherThanDividends|Realized|RevenueFrom|NonControllingInterest"),
    "leie": (r"Lease|RightOfUse", r"Receivable|Proceeds|Subleas"),
    "minoritet": (r"(Dividend|Redemption).*Non.?Controlling|DividendAndRedemption", r"Received"),
    "utbytte": (r"Dividend", r"Received|Hybrid(?!CapitalOwnersClass)"),
    "gjeld": (r"Borrowing|BondsIssued|LoansReceived|DebtInstrument|InterestBearing|LongTermLoan|LoansAndCredit|CorporateFinancing|ProjectFinancing|Overdraft",
              r"NonInterestBearing|Payable|^(?!.*(Loan|Borrowing)).*(Lease|RightOfUse)"),
}.items()}


def fordel(linjer, felter):
    """({felt: [linjer]}, resten). Hver linje hører til det første feltet den passer i."""
    ut, rest = {f: [] for f in felter}, []
    for k in linjer:
        ut.get(next((f for f in felter if LINJER[f][0].search(k) and not LINJER[f][1].search(k)), None), rest).append(k)
    return ut, rest


def regnskapsaar(rapport):
    """[(start, slutt)] for de hele årene med kontantstrøm, nyeste først."""
    return sorted({(a, b) for k, a, b in rapport.tall if a and k in (OPERATIV, OPERATIV + VIDERE, RESERVE) and 340 < esef.dager(a, b) < 390},
                  key=lambda p: p[1], reverse=True)


def kontantstroem(r, a, b):
    """({felt: verdi}, [det som må sees på]). Summene må stemme med endringen i kontanter, og linjene med summene."""
    slag = []
    for t in ("", VIDERE):   # hele konsernet, ellers videreført virksomhet
        for drift in (OPERATIV + t, RESERVE):
            sum_ = [r.v(a, b, x) for x in (drift, INVESTERING + t, FINANSIERING + t)]
            if None not in sum_:
                andre = [r.v(a, b, x) or 0 for x in VALUTAEFFEKT]
                slingring = 3 * esef.avrunding(sum_)
                stemmer = any(e is not None and abs(sum(sum_) + x - e) <= slingring for e in (r.v(a, b, k) for k in ENDRING)
                              for x in (0, andre[0], andre[1], sum(andre)))
                slag.append((not stemmer, t, sum_))
    if not slag:
        return {}, ["mangler summene i kontantstrømmen"]
    # Er linjene bare for videreført virksomhet, brukes den
    if any(VIDERE in k for k in r.linjer(INVESTERING, a, b)[0] or {}):
        slag = [x for x in slag if x[1]] or slag
    feil, t, (drift, inv, fin) = min(slag, key=lambda x: x[0])
    # Solgt virksomhet på egen linje er ikke med i investeringene, så den trekkes også fra her
    solgt = (r.linjer(OPERATIV + t, a, b)[0] or {}).get(OPERATIV + "DiscontinuedOperations", 0)
    ut, sjekk = {"drift": drift - solgt}, [f"kontantstrømmen summerer ikke til endringen i kontanter: {drift:.0f} {inv:.0f} {fin:.0f}"] if feil else []
    if t:
        sjekk.append("bare videreført virksomhet")
    for del_, navn, felter in (("investering", INVESTERING, ("investeringer", "leie")), ("finansiering", FINANSIERING, ("rente_finans", "leie", "minoritet", "utbytte"))):
        linjer, rest = r.linjer(navn + t, a, b)
        if rest or not linjer:
            sjekk.append(f"{del_}: " + ("ingen linjer" if not linjer else f"linjene avviker med {rest / 1e6:.1f} fra summen"))
        kjent, ukjent = fordel(linjer or {}, felter)
        for f, k in kjent.items():
            if k or f == "leie":
                ut[f] = ut.get(f, 0) - sum(linjer[x] for x in k)
        if navn == INVESTERING:
            sjekk += [f"ukjent investering: {k} {linjer[k] / 1e6:.1f}" for k in ukjent if linjer[k] < -0.1 * abs(drift)]
    if "minoritet" not in ut:   # står i egenkapitaloppstillingen når kontantstrømmen har alt utbytte på én linje
        ut["minoritet"] = abs(r.v(a, b, "DividendsPaid" + esef.MINORITET) or 0)
        ut["utbytte"] = ut.get("utbytte", 0) - ut["minoritet"]
    return ut, sjekk


def balanse(r, b):
    linjer, rest = r.linjer("EquityAndLiabilities", "", b)
    if not linjer:   # et tredje år i rapporten er uten balanse
        return {}, ["balansen: ingen linjer"]
    sjekk = [f"balansen: linjene avviker med {rest / 1e6:.1f}"] if rest else []
    ek, minoritet = r.v("", b, "Equity"), r.v("", b, "NoncontrollingInterests") or 0
    eiere = r.v("", b, "EquityAttributableToOwnersOfParent")
    return {"egenkapital": eiere if eiere is not None or ek is None else ek - minoritet, "kontanter": r.v("", b, "CashAndCashEquivalents", "Cash"),
            "gjeld": sum(linjer[k] for k in fordel(linjer, ["gjeld"])[0]["gjeld"])}, sjekk


def resultat(r, a, b):
    ut = {f: r.v(a, b, *navn) for f, navn in MERKELAPPER.items()}
    alt, min_, foer, per_aksje = (r.v(a, b, *x) for x in (["ProfitLoss"], ["ProfitLossAttributableToNoncontrollingInterests"], ["ProfitLossBeforeTax"], PER_AKSJE))
    if ut["nettoresultat"] is None and alt is not None:
        ut["nettoresultat"] = alt - (min_ or 0)
    if ut["skatt"] is None and None not in (foer, alt):
        ut["skatt"] = foer - alt + (ut["avviklet"] or 0)
    for f in ("rente", "opsjoner"):   # noen fører kostnadene med minus
        ut[f] = ut[f] and abs(ut[f])
    if (r.v(a, b, "AdjustmentsForSharebasedPayments") or 0) < 0:   # allerede trukket fra i kontantstrømmen fra drift
        ut["opsjoner"] = 0.0
    sjekk = [f"solgt virksomhet ga {ut['avviklet'] / 1e6:.0f}. Se om den er med i kontantstrømmen"] if ut["avviklet"] else []
    if ut["aksjer"] is None and per_aksje and ut["nettoresultat"]:
        ut["aksjer"] = ut["nettoresultat"] / per_aksje
        # Resultat per aksje har to desimaler. Er det nær null, blir aksjetallet for unøyaktig
        if abs(per_aksje) < 0.5:
            sjekk.append(f"antall aksjer er usikkert: {ut['aksjer'] / 1e6:.1f} fra {per_aksje} per aksje")
    return ut, sjekk


def tall_fra(rapporter):
    """({årsslutt: rad}, [det som må sees på]) fra [(rapport, dato, kilde)] med eldste først. Nyeste rapport vinner, men er kontantstrømmen,
    resultatet eller balansen ufullstendig der, brukes den forrige."""
    ut, sjekk = {}, {}
    for r, levert, kilde in rapporter:
        for a, b in regnskapsaar(r):
            for del_, (tall, feil), noekler in (("kontantstrøm", kontantstroem(r, a, b), ("drift", "investeringer")),
                                                ("resultat", resultat(r, a, b), ("omsetning", "nettoresultat")), ("balanse", balanse(r, b), tuple(BALANSE))):
                if b in ut and any(tall.get(k) is None for k in noekler):
                    continue
                rad = ut.setdefault(b, {f: None for f in FELT})
                rad.update({k: v / 1e6 if v is not None else None for k, v in tall.items()},
                           levert=levert, kilde=kilde, valuta=next((r.enhet[(k, a, b)] for k in (OPERATIV, OPERATIV + VIDERE, RESERVE) if (k, a, b) in r.enhet), None))
                sjekk[(b, del_)] = [f"{b[:4]} {x}" for x in feil]
    return ut, [x for _, liste_ in sorted(sjekk.items(), reverse=True) for x in liste_]


# --- Henting ---

def _newsweb(sti):
    return json.loads(hent(f"{KILDE}/v1/newsreader/{sti}", HODER, timeout=60))["data"]


def vedlegg(utsteder, fra="2022-01-01"):
    """[(id, dato)] for ESEF-pakkene i årsrapportmeldingene, eldste først. Samme fil ligger ofte i både den norske og den engelske meldingen."""
    ut, sett = [], set()
    for m in sorted(_newsweb(f"list?category=1001&issuer={utsteder}&fromDate={fra}&toDate={date.today()}")["messages"],
                    key=lambda m: m["publishedTime"], reverse=True):
        if not m["numbAttachments"]:
            continue
        for a in _newsweb(f"message?messageId={m['messageId']}")["message"]["attachments"]:
            navn, dato = a["name"].lower(), m["publishedTime"][:10]
            if navn.endswith((".zip", ".xbri")) and (navn, dato) not in sett:
                sett.add((navn, dato))
                ut.append((f"{m['messageId']}/{a['id']}", dato))
    return ut[::-1]


def hent_rapporter(rad, etter=None):
    """[(rapport, dato, kilde)] for årsrapportene levert etter en dato, eldste først."""
    ut = []
    for ref, dato in vedlegg(rad["newsweb"], etter or "2022-01-01"):
        melding, fil = ref.split("/")
        if etter and dato <= etter:
            continue
        try:
            r = esef.les(io.BytesIO(hent(f"{KILDE}/v1/newsreader/attachment?messageId={melding}&attachmentId={fil}", HODER, timeout=120)))
        except zipfile.BadZipFile as e:
            print(f"{rad['ticker']}: kunne ikke lese vedlegg {ref} ({e})", file=sys.stderr)
            continue
        if regnskapsaar(r):
            ut.append((r, dato, melding))
    return ut


# --- Kontroll ---

YAHOO = {"drift": "OperatingCashFlow", "investeringer": "CapitalExpenditure", "nettoresultat": "NetIncome", "egenkapital": "StockholdersEquity",
         "driftsresultat": "OperatingIncome", "aksjer": "OrdinarySharesNumber"}


def yahoo_tall(ticker):
    """{felt: {år: millioner}} for de siste fire årene, i regnskapets valuta."""
    svar = json.loads(hent(f"https://query1.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/{ticker}?symbol={ticker}"
                           f"&type={','.join('annual' + t for t in YAHOO.values())}&period1=1262304000&period2={int(time.time())}", HODER, timeout=30))
    per = {r["meta"]["type"][0]: r.get(r["meta"]["type"][0]) or [] for r in svar["timeseries"]["result"]}
    return {f: {p["asOfDate"][:4]: p["reportedValue"]["raw"] / 1e6 for p in per.get("annual" + t, []) if p} for f, t in YAHOO.items()}


def avvik(rader, yahoo, grense=0.03):
    """Linjer der årsrapporten og Yahoo er uenige."""
    per = {slutt[:4]: r for slutt, r in rader.items()}
    return [f"{f} {aar}: {'mangler' if per[aar][f] is None else f'{per[aar][f]:.1f}'} her, {y:.1f} hos Yahoo"
            for f, tall in yahoo.items() for aar, y in sorted(tall.items(), reverse=True)
            if aar in per and (per[aar][f] is None or abs(abs(per[aar][f]) - abs(y)) > grense * max(abs(y), 1))]


def omregnet(gamle, nye, grense=0.03):
    """År der en ny rapport har endret omsetningen. Da er virksomhet solgt eller ført på en ny måte, og eldre år er ikke sammenlignbare."""
    return [f"{b[:4]} omsetningen er endret fra {gamle[b]['omsetning']:.0f} til {r['omsetning']:.0f}. Eldre år må få en note"
            for b, r in sorted(nye.items(), reverse=True) if b in gamle and None not in (gamle[b]["omsetning"], r["omsetning"])
            and abs(r["omsetning"] - gamle[b]["omsetning"]) > grense * abs(gamle[b]["omsetning"])]


# --- Hendelser etter årsskiftet ---

# Ord i titler på børsmeldinger som kan bety nye aksjer, fusjon, oppkjøp, salg eller bud. Slikt er ikke med i årstallene.
HENDELSE = re.compile(r"(?i)merger|fusjon|fisjon|spin.?off|delist|take.?over|tender offer|voluntary offer|mandatory offer|tilbud|oppkjøp|acqui|"
                      r"kjøper|selger|divest|sale of|salg av|combination|sammenslåing|strategic review|rights issue|private placement|emisjon|"
                      r"subsequent offering|share issue|issue of shares|new shares|nye aksjer|consideration shares|vederlagsaksjer|share capital|"
                      r"aksjekapital|kapitalforhøyelse|kapitalnedsettelse|number of shares|antall aksjer|split|spleis")
INNSIDE = re.compile(r"(?i)insider|meldepliktig|notification of trade|nærstående|close associate")   # handel i egne aksjer, ikke en hendelse


def hendelser(utsteder, fra, til=None):
    """[(dato, id, tittel)] for børsmeldingene fra en dato der tittelen kan bety nye aksjer, fusjon, oppkjøp, salg eller bud, eldste først.
    Lange perioder hentes i biter, så ingen meldinger faller bort."""
    start, slutt, ut = date.fromisoformat(fra), date.fromisoformat(til) if til else date.today(), set()
    while start <= slutt:
        stopp = min(start + timedelta(days=90), slutt)
        for m in _newsweb(f"list?issuer={utsteder}&fromDate={start}&toDate={stopp}")["messages"]:
            tittel = " ".join(m["title"].split())
            if HENDELSE.search(tittel) and not INNSIDE.search(tittel):
                ut.add((m["publishedTime"][:10], str(m["messageId"]), tittel))
        start = stopp + timedelta(days=1)
    return sorted(ut)


def melding(nr):
    """Dato, tittel og tekst i én børsmelding, uten HTML."""
    m = _newsweb(f"message?messageId={nr}")["message"]
    tekst = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", m.get("body") or ""))).strip()
    return f"{m['publishedTime'][:10]} {' '.join(m['title'].split())}\n{tekst}"


def aksjer_naa(ticker):
    """(dato, millioner) for det siste aksjeantallet Yahoo har fra en kvartalsrapport, eller None."""
    naa = int(time.time())
    svar = json.loads(hent(f"https://query1.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/{ticker}?symbol={ticker}"
                           f"&type=quarterlyOrdinarySharesNumber&period1={naa - 500 * 86400}&period2={naa}", HODER, timeout=30))
    rader = sorted((p["asOfDate"], p["reportedValue"]["raw"] / 1e6) for r in svar["timeseries"]["result"]
                   for p in r.get("quarterlyOrdinarySharesNumber") or [] if p)
    return rader[-1] if rader else None


def vis_hendelser(fra, valgt=None):
    """Skriver ut børsmeldingene og endringen i aksjeantallet for hvert selskap, som grunnlag for «advarsel» og «utelatt»."""
    tall = les()

    def en(rad):
        try:
            naa = aksjer_naa(rad["ticker"])
        except Exception:   # Yahoo er bare til hjelp, meldingene er det viktige
            naa = None
        try:
            return rad, hendelser(rad["newsweb"], fra), naa, None
        except Exception as e:
            return rad, [], naa, e
    with ThreadPoolExecutor(3) as pool:
        for rad, funn, naa, feil in pool.map(en, [r for r in liste() if (r["ticker"] in valgt if valgt else not r["utelatt"])]):
            rader = tall.get(rad["ticker"])
            linje = f"{rad['ticker']} {rad['navn']}: {len(funn)} meldinger"
            if naa and rader:   # utvannet snitt kan ligge noen prosent over antallet aksjer, så det er endringen fra måned til måned som teller
                siste = max(rader)
                linje += (f", Yahoo har {naa[1]:.1f} mill. aksjer per {naa[0]}, {(naa[1] / rader[siste]['aksjer'] - 1) * 100:+.1f} % mot utvannet snitt"
                          f" for {siste[:4]} som modellen bruker")
            print("\n    ".join([linje, *(f"{d} https://newsweb.oslobors.no/message/{nr} {t}" for d, nr, t in funn),
                                  *([f"feilet ({feil})"] if feil else [])]), flush=True)


def skriv(tall):
    with open(TALL, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";", lineterminator="\n")
        w.writerow(["ticker", "slutt", "levert", "kilde", "valuta", *FELT])
        for t in sorted(tall):
            for slutt, r in sorted(tall[t].items(), reverse=True):
                w.writerow([t, slutt, r["levert"], r["kilde"], r["valuta"], *("" if r[x] is None else f"{r[x]:.3f}".rstrip("0").rstrip(".") for x in FELT)])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tickers")
    ap.add_argument("--meldinger", metavar="DATO", help="vis børsmeldinger fra datoen om nye aksjer, fusjoner, oppkjøp og salg, og oppdater ikke tallene")
    ap.add_argument("--melding", metavar="ID", nargs="+", help="vis teksten i børsmeldingene")
    a = ap.parse_args(argv)
    valgt = {t.strip().upper() for t in a.tickers.split(",")} if a.tickers else None
    if a.melding:
        return print("\n\n".join(melding(nr) for nr in a.melding))
    if a.meldinger:
        return vis_hendelser(a.meldinger, valgt)
    tall = les(noter=False)

    def en(rad):
        t = rad["ticker"]
        try:
            gamle = tall.get(t, {})
            nye, sjekk = tall_fra(hent_rapporter(rad, max((r["levert"] for r in gamle.values()), default=None)))
            return t, {**gamle, **nye}, omregnet(gamle, nye) + sjekk, yahoo_tall(t)
        except Exception as e:   # ett selskap skal ikke stoppe resten
            return t, None, [f"feilet ({e})"], {}
    yahoo = {}
    with ThreadPoolExecutor(3) as pool:
        for t, rader, sjekk, yahoo[t] in pool.map(en, [r for r in liste() if (r["ticker"] in valgt if valgt else not r["utelatt"])]):
            if rader:
                tall[t] = rader
            print("\n    ".join([f"{t}:", *sjekk]), flush=True)
    skriv(tall)
    med_noter = les()
    for t, y in yahoo.items():
        print("\n    ".join([f"{t}: {mangler(med_noter.get(t)) or 'klar'}", *avvik(med_noter.get(t, {}), y)]))
    print("\n".join(glemte_noter()))


if __name__ == "__main__":
    main()
