"""Europeiske og kanadiske selskaper som rapporterer til SEC (europa.csv og kanada.csv).

Resten av programmet regner på amerikanske merkelapper (us-gaap), dollar og kvartalsrapporter. Her oversettes
regnskapet til samme form, så modellen er den samme for alle:
  - IFRS-merkelapper blir til de us-gaap-merkelappene sec_inputs leser.
  - Årsrapporten 20-F teller som 10-K, og 6-K som 10-Q.
  - Beløp regnes om til dollar med dagens kurs for alle år, så veksten måles i selskapets egen valuta.
  - Aksjer regnes om til det som handles i USA (ADR), f.eks. 4 vanlige aksjer per ADR for Diageo.
  - Leie og renter: IFRS lar selskapene føre avdrag på leieavtaler og betalte renter som finansiering. Etter
    amerikanske regler er de driftskostnader, så de trekkes fra kontantstrømmen her. Leiegjeld telles ikke som gjeld.
"""
import csv, os, re
from collections import Counter
from datetime import date
from . import kurser, sec_inputs

MAPPE = os.path.dirname(os.path.abspath(__file__))
LISTER = [os.path.join(MAPPE, f) for f in ("europa.csv", "kanada.csv")]

LAND = {
    "NO": "Norge", "SE": "Sverige", "DK": "Danmark", "FI": "Finland", "GB": "Storbritannia", "IE": "Irland", "CH": "Sveits",
    "NL": "Nederland", "DE": "Tyskland", "FR": "Frankrike", "BE": "Belgia", "LU": "Luxembourg", "ES": "Spania", "IT": "Italia",
    "GR": "Hellas", "MC": "Monaco", "CY": "Kypros", "JE": "Jersey", "GG": "Guernsey", "IM": "Man", "GI": "Gibraltar",
    "BM": "Bermuda", "FO": "Færøyene", "CA": "Canada",
}

# us-gaap-merkelapp -> IFRS-merkelapper, den første som finnes for en periode brukes
IFRS = {
    "ShareBasedCompensation": ["AdjustmentsForSharebasedPayments", "ExpenseFromSharebasedPaymentTransactionsWithEmployees",
                               "ExpenseFromSharebasedPaymentTransactionsInWhichGoodsOrServicesReceivedDidNotQualifyForRecognitionAsAssets",
                               "ExpenseFromEquitysettledSharebasedPaymentTransactions"],
    "WeightedAverageNumberOfDilutedSharesOutstanding": ["AdjustedWeightedAverageShares", "WeightedAverageShares"],
    "EarningsPerShareDiluted": ["DilutedEarningsLossPerShare", "BasicAndDilutedEarningsLossPerShare", "DilutedEarningsLossPerShareFromContinuingOperations",
                            "BasicEarningsLossPerShare", "BasicEarningsLossPerShareFromContinuingOperations"],
    "OperatingIncomeLoss": ["ProfitLossFromOperatingActivities", "ProfitLossBeforeTax"],
    "IncomeTaxExpenseBenefit": ["IncomeTaxExpenseContinuingOperations"],
    "DepreciationDepletionAndAmortization": [
        "DepreciationAndAmortisationExpense", "AdjustmentsForDepreciationAndAmortisationExpense",
        "DepreciationAmortisationAndImpairmentLossReversalOfImpairmentLossRecognisedInProfitOrLoss",
        "AdjustmentsForDepreciationAndAmortisationExpenseAndImpairmentLossReversalOfImpairmentLossRecognisedInProfitOrLoss"],
    "NetIncomeLoss": ["ProfitLossAttributableToOwnersOfParent", "ProfitLossAttributableToOrdinaryEquityHoldersOfParentEntity", "ProfitLoss"],
    "Revenues": ["Revenue", "RevenueFromContractsWithCustomers", "RevenueAndOperatingIncome",
                 "RevenueFromSaleOfGoods"],   # Novartis og Sanofi oppgir bare varesalget samlet
    "PaymentsOfDividends": ["DividendsPaidClassifiedAsFinancingActivities", "DividendsPaidToEquityHoldersOfParentClassifiedAsFinancingActivities",
                            "DividendsPaidOrdinaryShares", "DividendsPaid"],
    "InterestExpense": ["InterestExpense", "InterestExpenseOnBorrowings", "FinanceCosts", "InterestPaidClassifiedAsOperatingActivities",
                        "InterestPaidClassifiedAsFinancingActivities"],
    "StockholdersEquity": ["EquityAttributableToOwnersOfParent", "Equity"],
    "CashAndCashEquivalentsAtCarryingValue": ["CashAndCashEquivalents", "Cash"],
    "DebtLongtermAndShorttermCombinedAmount": ["Borrowings"],
    "LongTermDebtNoncurrent": ["LongtermBorrowings", "NoncurrentPortionOfNoncurrentBorrowings", "NoncurrentPortionOfNoncurrentBondsIssued"],
    "LongTermDebtCurrent": ["CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings", "CurrentPortionOfLongtermBorrowings"],
    "ShortTermBorrowings": ["ShorttermBorrowings"],
    "LongTermDebt": ["BondsIssued"],
}
DRIFT = ["CashFlowsFromUsedInOperatingActivities", "CashFlowsFromUsedInOperatingActivitiesContinuingOperations"]
INVESTERING = ["PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities"]
IMMATERIELT = ["PurchaseOfIntangibleAssetsClassifiedAsInvestingActivities"]
INVESTERING_SAMLET = ["PurchaseOfPropertyPlantAndEquipmentIntangibleAssetsOtherThanGoodwillInvestmentPropertyAndOtherNoncurrentAssets"]
LEIE = ["PaymentsOfLeaseLiabilitiesClassifiedAsFinancingActivities", "DepreciationRightofuseAssets"]
RENTE_FINANS = ["InterestPaidClassifiedAsFinancingActivities"]
# Rederiene fører ofte kjøp av skip med egne merkelapper som mangler i SECs datatjeneste, og skip må erstattes.
# Uten en nedre grense ville kontantstrømmen, og dermed verdien, blitt langt for høy.
SKIP = {"Marine Shipping", "Oil & Gas Midstream"}
# Oljeselskaper med det meste av virksomheten på norsk sokkel betaler selskapsskatt og særskatt, til sammen 78 %.
# ROIC regnes derfor med skattekostnaden i regnskapet, og med satsen bare i år der den mangler. Kontantstrømmen er etter betalt skatt, så beregnet verdi er den samme.
SOKKELSKATT = 0.78
NORSK_SOKKEL = {"EQNR", "AKRBP.OL", "VAR.OL", "DNO.OL"}
SKATT_TEKST = "Avkastningen på kapitalen (ROIC) er regnet med skattekostnaden i regnskapet, fordi oljeselskaper på norsk sokkel betaler 78 % skatt."
VALUTA = re.compile(r"[A-Z]{3}$")
BRUKT = {t for tagger in sec_inputs.FIELDS.values() for t in tagger} | set(sec_inputs.CAPEX_RESERVE) | set(sec_inputs.UTLEIE) | sec_inputs.EIENDOM


def _rader():
    for fil in LISTER:
        with open(fil, encoding="utf-8", newline="") as f:
            yield from csv.DictReader(f, delimiter=";")


def selskaper(utelat=()):
    """Selskapene i europa.csv og kanada.csv på samme form som universe.sp500(), uten SEC-numrene i `utelat` (allerede med).
    Kanadiske selskaper handles på samme aksjer i USA og Canada, så aksjer_per_adr er 1 for dem."""
    return [{"ticker": r["ticker"], "navn": r["navn"], "sektor": r["sektor"], "bransje": r["bransje"], "cik": int(r["cik"]),
             "cik_alt": [], "land": r["land"], "skjema": r["skjema"], "aksjer_per_adr": float(r["aksjer_per_adr"]),
             "adr_dato": r["adr_dato"]}
            for r in _rader() if int(r["cik"]) not in utelat]


def hjemland():
    """SEC-nummer -> landkode for alle selskapene i europa.csv og kanada.csv, også dem som er med i S&P 500 og derfor
    regnes som amerikanske (f.eks. Accenture i Irland og Lululemon i Canada). Nettsiden viser landet deres, se screener.merk_indekser."""
    return {int(r["cik"]): r["land"] for r in _rader()}


def kurs_i_dollar(valuta, lager, til="USD"):
    """Dollar per enhet av valutaen, eller en annen valuta med `til` (kroner for aksjer på Oslo Børs).
    `lager` er en dict som holder på kursene gjennom en kjøring."""
    if valuta == til:
        return 1.0
    par = valuta if til == "USD" else valuta + til
    if par not in lager:
        kurs = kurser.yahoo_chart(f"{valuta}{til}=X", "5d", "1d")[0]
        if not kurs or kurs <= 0:
            raise RuntimeError(f"fikk ikke valutakurs for {valuta}")
        lager[par] = kurs
    return lager[par]


def _skjema(f):
    return re.sub(r"^(20-F|40-F)", "10-K", re.sub(r"^6-K", "10-Q", f))


def _periode(x):
    return x.get("start"), x["end"]


def regnskapsvaluta(cf):
    """Valutaen i kontantstrømmen i den nyeste rapporten. Noen viser også en omregning til dollar ved siden av,
    men bare for siste år, så valutaen med flest tall vinner."""
    enheter = [(x["filed"], u) for ns, tagger in (("ifrs-full", DRIFT), ("us-gaap", ["NetCashProvidedByUsedInOperatingActivities"]))
               for t in tagger for u, arr in cf["facts"].get(ns, {}).get(t, {}).get("units", {}).items() if VALUTA.match(u) for x in arr]
    if not enheter:
        return None
    siste = max(f for f, _ in enheter)
    return Counter(u for f, u in enheter if f == siste).most_common(1)[0][0]


def _en_valuta(units, valuta):
    """Alle tall for en merkelapp. Har en periode tall i regnskapsvalutaen, droppes de andre valutaene."""
    hoved = {_periode(x) for u, arr in units.items() if u.split("/")[0] == valuta for x in arr}
    return [(u, x) for u, arr in units.items() for x in arr
            if not VALUTA.match(u.split("/")[0]) or u.split("/")[0] == valuta or _periode(x) not in hoved]


def _velg(g, tagger, valuta):
    """{(periode, innsendt): (enhet, post)}: første merkelapp som har perioden, vinner."""
    ut, sett = {}, set()
    for t in tagger:
        nye = _en_valuta(g.get(t, {}).get("units", {}), valuta)
        for u, x in nye:
            if _periode(x) not in sett:
                ut[(_periode(x), x["filed"])] = (u, x)
        sett |= {_periode(x) for _, x in nye}
    return ut


def fra_ifrs(g, valuta):
    """Oversetter IFRS-tallene til us-gaap-merkelapper: {merkelapp: [(enhet, post)]}."""
    ut = {mal: list(_velg(g, tagger, valuta).values()) for mal, tagger in IFRS.items()}

    def belop(tagger):
        poster = {}
        for (per, innsendt), (u, x) in sorted(_velg(g, tagger, valuta).items(), key=lambda p: p[0][1]):
            poster[(per, u)] = abs(x["val"])   # siste innsending vinner
        return lambda per, u: poster.get((per, u))
    leie, rente = belop(LEIE), belop(RENTE_FINANS)
    ut["NetCashProvidedByUsedInOperatingActivities"] = [
        (u, {**x, "val": x["val"] - (leie(per, u) or 0) - (rente(per, u) or 0)})
        for (per, _), (u, x) in _velg(g, DRIFT, valuta).items()]
    immaterielt = belop(IMMATERIELT)
    varige = _velg(g, INVESTERING, valuta)
    perioder = {per for per, _ in varige}
    ut["PaymentsToAcquirePropertyPlantAndEquipment"] = [
        (u, {**x, "val": abs(x["val"]) + (immaterielt(per, u) or 0)}) for (per, _), (u, x) in varige.items()
    ] + [(u, x) for (per, _), (u, x) in _velg(g, INVESTERING_SAMLET, valuta).items() if per not in perioder]
    return ut


def splitt_uten_nye_aksjer(cf, dato, forhold):
    """True når aksjeantallet for samme regnskapsår er likt i rapporter før og etter datoen. Da ble bare antall
    aksjer per ADR endret, ikke antall aksjer i selskapet. None når rapportene ikke kan svare."""
    for ns, tagger in (("ifrs-full", IFRS["WeightedAverageNumberOfDilutedSharesOutstanding"]),
                       ("us-gaap", ["WeightedAverageNumberOfDilutedSharesOutstanding", "WeightedAverageNumberOfSharesOutstandingBasic"])):
        for t in tagger:
            for_, etter = {}, {}
            for arr in cf["facts"].get(ns, {}).get(t, {}).get("units", {}).values():
                for x in sorted(arr, key=lambda x: x["filed"]):
                    if x["val"] > 0:
                        if x["filed"] < dato.isoformat():
                            for_[_periode(x)] = x["val"]
                        else:
                            etter.setdefault(_periode(x), x["val"])
            felles = sorted(set(for_) & set(etter), key=lambda p: p[1])
            if felles:
                hopp = etter[felles[-1]] / for_[felles[-1]]
                return abs(hopp / forhold - 1) > abs(hopp - 1)
    return None


def investering_minst_avskrivning(g):
    """Setter investeringene per periode til det høyeste av rapporterte investeringer og avskrivninger."""
    utg, avskr = _velg(g, sec_inputs.FIELDS["capex"], "USD"), _velg(g, sec_inputs.FIELDS["dep"], "USD")
    siste = {}
    for (per, _), (u, x) in sorted(utg.items(), key=lambda p: p[0][1]):
        siste[per] = abs(x["val"])
    for t in sec_inputs.FIELDS["capex"]:
        g.pop(t, None)
    poster = [{**x, "val": max(x["val"], siste.get(per, 0))} for (per, _), (u, x) in avskr.items()]
    med = {per for per, _ in avskr}
    poster += [x for (per, _), (u, x) in utg.items() if per not in med]
    g[sec_inputs.FIELDS["capex"][0]] = {"units": {"USD": poster}}


def tilpass(cf, adr, adr_dato, splitter, valutakurser, skip=False, til="USD"):
    """(regnskap i us-gaap-form, dollar og ADR-er, ekte splitter, valuta, dollar per valutaenhet).
    Handles aksjen i en annen valuta enn dollar, er beløpene i den valutaen (`til`), men merkelappene heter fortsatt USD."""
    valuta = regnskapsvaluta(cf)
    if valuta is None:
        return None
    ekte = []
    for d, f in splitter:
        endret_adr = splitt_uten_nye_aksjer(cf, d, f)
        if endret_adr is None and d.isoformat() <= adr_dato:
            endret_adr = False
        if not endret_adr:
            ekte.append((d, f))   # også helt ferske splitter: ingen rapport etterpå, så alle tall må justeres
        elif d.isoformat() > adr_dato:
            adr /= f              # forholdet i europa.csv er fra før endringen

    def om(u, x):
        penger, _, per = u.partition("/")
        v = x["val"]
        if VALUTA.match(penger):
            v = v * kurs_i_dollar(penger, valutakurser, til) * (adr if per == "shares" else 1)
        elif u == "shares":
            v = v / adr
        return {**x, "val": v, "form": _skjema(x.get("form", ""))}

    ifrs, gaap = cf["facts"].get("ifrs-full", {}), cf["facts"].get("us-gaap", {})
    kilder = [{t: _en_valuta(v.get("units", {}), valuta) for t, v in gaap.items() if t in BRUKT}, fra_ifrs(ifrs, valuta) if ifrs else {}]
    felles = {}
    for kilde in kilder:
        for t, poster in kilde.items():
            for u, x in poster:
                enhet = "USD" + u[3:] if VALUTA.match(u.split("/")[0]) else u
                felles.setdefault(t, {"units": {}})["units"].setdefault(enhet, []).append(om(u, x))
    if skip:
        investering_minst_avskrivning(felles)
    dei = {t: {"units": {u: [om(u, x) for x in arr] for u, arr in v.get("units", {}).items()}}
           for t, v in cf["facts"].get("dei", {}).items() if t == "EntityCommonStockSharesOutstanding"}
    return {"entityName": cf.get("entityName"), "facts": {"us-gaap": felles, "dei": dei}}, ekte, valuta, kurs_i_dollar(valuta, valutakurser, til)


def rapporter_i_dollar(rapporter, kurs):
    """Gjelden fra balansen i årsrapportene (xbrl_gjeld) ligger lagret i selskapets valuta."""
    return [{**p, "g": {d: v * kurs for d, v in p.get("g", {}).items()}, "r": {d: v * kurs for d, v in p.get("r", {}).items()}}
            for p in rapporter]


def merknad(s, valuta, regnskap, i_dag=None):
    """Forklaringen som vises på aksjesiden for et europeisk eller kanadisk selskap."""
    deler = []
    if valuta != "USD":
        deler.append(f"Regnskapet er i {valuta} og regnet om til dollar med dagens kurs. Beregnet verdi endrer seg derfor også med valutakursen.")
    if s.get("bransje") in SKIP:
        deler.append("Investeringene er satt minst like høye som avskrivningene, fordi rederier ofte fører kjøp av skip slik at de mangler i SECs datatjeneste.")
    if s.get("ticker") in NORSK_SOKKEL:
        deler.append(SKATT_TEKST)
    n = s["aksjer_per_adr"]
    if n != 1:
        deler.append(f"Tallene gjelder én ADR, som handles i USA og tilsvarer {f'{n:g}'.replace('.', ',')} vanlige aksjer.")
    if ((i_dag or date.today()) - date.fromisoformat(regnskap)).days > 200:
        deler.append(f"Siste regnskap i SECs datatjeneste er per {regnskap}. Nyere halvårs- og kvartalstall er ikke med.")
    deler.append("Modellen er bare testet på S&P 500, og avkastningskravet og den evige veksten er satt etter amerikanske forhold.")
    return " ".join(deler)
