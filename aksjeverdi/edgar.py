"""Henter regnskapstall fra SEC EDGAR (XBRL companyfacts) og regner ut nøkkeltallene."""
import json
from datetime import date
from .http import hent

URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"

DRIFTSRESULTAT = ["OperatingIncomeLoss", "NetIncomeLoss"]
NETTORESULTAT = ["NetIncomeLoss", "ProfitLoss", "NetIncomeLossAvailableToCommonStockholdersBasic"]
KONTANTSTROM_DRIFT = ["NetCashProvidedByUsedInOperatingActivities",
                      "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"]
CAPEX = ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets",
         "PaymentsForCapitalImprovements"]
UTBYTTE = ["PaymentsOfDividendsCommonStock", "PaymentsOfDividends"]
EGENKAPITAL = ["StockholdersEquity",
               "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"]
AKSJER_SNITT = ["WeightedAverageNumberOfDilutedSharesOutstanding",
                "WeightedAverageNumberOfSharesOutstandingBasic"]


def hent_fakta(cik):
    return json.loads(hent(URL.format(cik=cik)))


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
    """Rentebærende gjeld per dato."""
    lang = balanse(fakta, ["LongTermDebt", "LongTermDebtAndCapitalLeaseObligations"])
    if not lang:
        a = balanse(fakta, ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligationsNoncurrent"])
        b = balanse(fakta, ["LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent"])
        lang = {d: v + b.get(d, 0) for d, v in a.items()}
    kort = balanse(fakta, ["ShortTermBorrowings", "CommercialPaper"])
    return {d: v + kort.get(d, 0) for d, v in lang.items()}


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
    gjeld_ek = (gj or 0) / ek_siste if ek_siste and ek_siste > 0 else None

    # historisk vekst i FCF (fallback: nettoresultat), inntil 5 år tilbake
    def hist_vekst(serie):
        datoer = sorted(serie)[-6:]
        if len(datoer) < 3:
            return None
        n = len(datoer) - 1
        s, e = serie[datoer[0]], serie[datoer[-1]]
        if s <= 0 or e <= 0:
            return None
        return (e / s) ** (1 / n) - 1

    vekst_hist = hist_vekst(fcf)
    if vekst_hist is None:
        vekst_hist = hist_vekst(netto)
    utb_hist = hist_vekst(utb) if utb else None

    drift_serie = [drift.get(d, netto[d]) for d in aar[-7:]]
    return {
        "periode": siste.isoformat(),
        "aksjer": aksjer,
        "eps": netto[siste] / aksjer,
        "fcf_ps": fcf[siste] / aksjer,
        "roe": roe,
        "resultater_7aar": drift_serie,
        "vekst_hist": vekst_hist,
        "utbytte_ps": max(utb.get(siste, 0), 0) / aksjer,
        "utbyttevekst_hist": utb_hist,
        "gjeld_ek": gjeld_ek,
    }
