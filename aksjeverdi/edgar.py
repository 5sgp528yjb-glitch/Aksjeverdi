"""Henter regnskapstall fra SEC EDGAR (XBRL companyfacts) og regner ut nøkkeltallene."""
import json, urllib.error
from datetime import date
from .http import hent

URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"

DRIFTSRESULTAT = ["OperatingIncomeLoss", "NetIncomeLoss"]
NETTORESULTAT = ["NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss"]
KONTANTSTROM_DRIFT = ["NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByOperatingActivities",
                      "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"]
CAPEX = ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets",
         "PaymentsToAcquirePropertyPlantAndEquipmentAndIntangibleAssets",
         "PaymentsForCapitalImprovements"]
UTBYTTE = ["PaymentsOfDividendsCommonStock", "PaymentsOfDividends"]
EGENKAPITAL = ["StockholdersEquity",
               "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"]
AKSJER_SNITT = ["WeightedAverageNumberOfDilutedSharesOutstanding",
                "WeightedAverageNumberOfSharesOutstandingBasic"]


def hent_fakta(cik):
    """Regnskapstallene SEC har for selskapet. Noen selskaper har levert årsrapporten uten maskinlesbare tall (XBRL),
    f.eks. nye kanadiske selskaper med 40-F. Da svarer SEC 404, og selskapet hoppes over med den grunnen."""
    try:
        return json.loads(hent(URL.format(cik=cik)))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise ManglerData("SEC har ingen regnskapstall for selskapet i maskinlesbar form") from e
        raise


def nyere_rapport(cik, siste):
    """Periodeslutt for en 10-Q/10-K som er levert, men som mangler i companyfacts, ellers None.
    SECs sammendrag henger av og til flere kvartaler etter, særlig for kraftselskaper og eiendom."""
    r = json.loads(hent(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json"))["filings"]["recent"]
    slutt = max((b for f, b in zip(r["form"], r["reportDate"]) if f in ("10-Q", "10-K")), default="")
    # noen dagers forskjell er samme periode (52-ukersår)
    return slutt if slutt and (_dato(slutt) - _dato(siste)).days > 20 else None


def _dato(s):
    return date.fromisoformat(s)


def _poster(fakta, konsept, enhet="USD", taksonomi="us-gaap"):
    try:
        return fakta["facts"][taksonomi][konsept]["units"][enhet]
    except KeyError:
        return []


def aarlig(fakta, konsepter, enhet="USD"):
    """Årstall fra 10-K: {periodeslutt: verdi}. Første konsept med data vinner per år."""
    ut = {}
    for k in konsepter:
        for p in _poster(fakta, k, enhet):
            if not p.get("form", "").startswith("10-K") or "start" not in p:
                continue
            dager = (_dato(p["end"]) - _dato(p["start"])).days
            if not 340 <= dager <= 390:
                continue
            slutt = _dato(p["end"])
            # behold verdi fra siste innlevering for perioden, men ikke overstyr tidligere konsept
            if slutt in ut and ut[slutt][0] != k:
                continue
            if slutt not in ut or p["filed"] >= ut[slutt][2]:
                ut[slutt] = (k, p["val"], p["filed"])
    return {d: v for d, (_, v, _) in sorted(ut.items())}


def balanse(fakta, konsepter, enhet="USD"):
    """Balansetall (øyeblikk) fra 10-K/10-Q: {dato: verdi}."""
    ut = {}
    for k in konsepter:
        for p in _poster(fakta, k, enhet):
            if "start" in p or not p.get("form", "").startswith(("10-K", "10-Q")):
                continue
            d = _dato(p["end"])
            if d not in ut:
                ut[d] = p["val"]
        if ut:
            break
    return dict(sorted(ut.items()))


def gjeld(fakta):
    """Rentebærende gjeld per dato (langsiktig inkl. kortsiktig del + kortsiktige lån)."""
    total = balanse(fakta, ["LongTermDebt", "LongTermDebtAndCapitalLeaseObligations", "DebtLongtermAndShorttermCombinedAmount"])
    a = balanse(fakta, ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligationsNoncurrent"])
    b = balanse(fakta, ["LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent", "DebtCurrent"])
    kort = balanse(fakta, ["ShortTermBorrowings", "CommercialPaper"])
    ut = {d: v + b.get(d, 0) + kort.get(d, 0) for d, v in a.items()}
    for d, v in total.items():
        ut[d] = v + kort.get(d, 0)
    return ut


def _naermeste(serie, dato, maks_dager=100):
    beste = None
    for d, v in serie.items():
        avstand = abs((d - dato).days)
        if avstand <= maks_dager and (beste is None or avstand < beste[0]):
            beste = (avstand, v)
    return None if beste is None else beste[1]


def aksjer_siste(fakta):
    """Utvannet antall aksjer fra siste rapport (10-K eller 10-Q), slik at splitter fanges opp."""
    for k in AKSJER_SNITT:
        poster = [p for p in _poster(fakta, k, "shares")
                  if p.get("form", "").startswith(("10-K", "10-Q")) and p.get("val")]
        if poster:
            p = max(poster, key=lambda p: (p["end"], p["filed"]))
            return p["val"]
    return None


class ManglerData(Exception):
    pass


def nokkeltall(fakta):
    """Regner ut tallgrunnlaget som verdsettelsen trenger."""
    drift = aarlig(fakta, DRIFTSRESULTAT)
    netto = aarlig(fakta, NETTORESULTAT)
    ocf = aarlig(fakta, KONTANTSTROM_DRIFT)
    capex = aarlig(fakta, CAPEX)
    utb = aarlig(fakta, UTBYTTE)
    ek = balanse(fakta, EGENKAPITAL)
    if len(netto) < 3 or len(ocf) < 3:
        raise ManglerData("for få år med resultat/kontantstrøm")

    aar = sorted(netto)
    siste = aar[-1]
    if (date.today() - siste).days > 550:
        raise ManglerData(f"siste årsregnskap er gammelt ({siste})")

    fcf = {d: v - capex.get(d, 0) for d, v in ocf.items()}
    if siste not in ocf:
        raise ManglerData("mangler kontantstrøm for siste år")
    aksjer = aksjer_siste(fakta)
    if not aksjer:
        raise ManglerData("mangler antall aksjer")

    # ROE: normalisert snitt siste (inntil) 5 år, resultat / egenkapital ved årsslutt
    roes = []
    for d in aar[-5:]:
        e = _naermeste(ek, d, 15)
        if e and e > 0:
            roes.append(netto[d] / e)
    if not roes:
        raise ManglerData("negativ eller manglende egenkapital")
    roe = sum(roes) / len(roes)

    ek_siste = _naermeste(ek, siste, 15)
    gj = _naermeste(gjeld(fakta), siste, 15)
    gjeld_ek = gj / ek_siste if gj is not None and ek_siste and ek_siste > 0 else None

    # Driftsresultat per år, men et år med negativt nettoresultat telles også som underskuddsår
    drift_serie = [min(drift.get(d, netto[d]), netto[d]) if netto[d] < 0 else drift.get(d, netto[d])
                   for d in aar[-7:]]
    return {
        "periode": siste.isoformat(),
        "aksjer": aksjer,
        "eps": netto[siste] / aksjer,
        "fcf_ps": fcf[siste] / aksjer,
        "roe": roe,
        "resultater_7aar": drift_serie,
        "fcf_serie": [fcf[d] for d in sorted(fcf)[-6:]],
        "netto_serie": [netto[d] for d in aar[-6:]],
        "utbytte_ps": max(utb.get(siste, 0), 0) / aksjer,
        "utbytte_serie": [utb[d] for d in sorted(utb)[-6:]],
        "gjeld_ek": gjeld_ek,
    }
