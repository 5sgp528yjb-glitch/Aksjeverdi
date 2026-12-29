"""Europeiske selskaper som ikke rapporterer til SEC, med regnskapstall ført inn for hånd fra selskapenes egne rapporter.

Tallene ligger i egne_regnskap.json, i millioner (resultat per aksje i hele tall), nyeste år først. De gjøres om til samme
form som SECs IFRS-tall, så resten av programmet er likt. Aksjene handles på hjemmebørsen, og alt vises i den valutaen.

Oppdatere: legg nytt helår først i alle listene, og bytt «siste12» (siste 12 måneder = helår + halvår i år - halvår i fjor).
"""
import json, os
from datetime import date

FIL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "egne_regnskap.json")
SKJEMA = "egen"

FLYT = {
    "omsetning": "Revenue", "driftsresultat": "ProfitLossFromOperatingActivities", "skatt": "IncomeTaxExpenseContinuingOperations",
    "nettoresultat": "ProfitLossAttributableToOwnersOfParent", "avskrivninger": "DepreciationAndAmortisationExpense",
    "drift": "CashFlowsFromUsedInOperatingActivities",
    "investeringer": "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
    "immaterielt": "PurchaseOfIntangibleAssetsClassifiedAsInvestingActivities",
    "leie": "PaymentsOfLeaseLiabilitiesClassifiedAsFinancingActivities",
    "rente_finans": "InterestPaidClassifiedAsFinancingActivities", "rente": "InterestExpense",
    "opsjoner": "AdjustmentsForSharebasedPayments", "utbytte": "DividendsPaidClassifiedAsFinancingActivities",
    "aksjer": "AdjustedWeightedAverageShares", "eps": "DilutedEarningsLossPerShare",
}
BALANSE = {"egenkapital": "EquityAttributableToOwnersOfParent", "kontanter": "CashAndCashEquivalents", "gjeld": "Borrowings"}


def les():
    with open(FIL, encoding="utf-8") as f:
        return json.load(f)


def selskaper():
    """Samme form som utland.selskaper()."""
    return [{"ticker": t, "navn": s["navn"], "sektor": s["sektor"], "bransje": s["bransje"], "cik": None, "cik_alt": [],
             "land": s["land"], "skjema": SKJEMA, "aksjer_per_adr": 1.0, "adr_dato": "2000-01-01", "egne": s}
            for t, s in les().items()]


def fakta(s):
    """Tallene på samme form som SECs companyfacts. Engangsbeløp i «engangs» trekkes fra."""
    valuta, innsendt = s["valuta"], max(s["siste12"])   # ingen eldre dato: aksjetallene er allerede justert for splitter
    enheter = {"aksjer": "shares", "eps": valuta + "/shares"}
    engangs = s.get("engangs") or {"perioder": [], "belop": {}}
    g = {}

    def legg_til(felt, verdi, slutt, skjema, start=None, periode=None):
        if periode in engangs["perioder"]:
            verdi -= engangs["belop"].get(felt, 0)
        post = {"end": slutt, "val": verdi * (1 if felt == "eps" else 1e6), "filed": innsendt, "form": skjema, "accn": "egen",
                **({"start": start} if start else {})}
        merkelapp = {**FLYT, **BALANSE}[felt]
        g.setdefault(merkelapp, {"units": {}})["units"].setdefault(enheter.get(felt, valuta), []).append(post)

    for i, aar in enumerate(s["aar"]):
        for felt in FLYT:
            if felt in s:
                legg_til(felt, s[felt][i], f"{aar}-12-31", "20-F", f"{aar}-01-01", str(aar))
        for felt in BALANSE:
            legg_til(felt, s[felt][i], f"{aar}-12-31", "20-F")
    for slutt, tall in s["siste12"].items():   # et helt år fram til halvårsslutt, så sec_inputs bruker det som siste 12 måneder
        d = date.fromisoformat(slutt)
        start = date(d.year - 1, d.month + 1, 1).isoformat()
        for felt, verdi in tall.items():
            legg_til(felt, verdi, slutt, "6-K", start, slutt)
    return {"entityName": s["navn"], "facts": {"ifrs-full": g}}


def merknad(s, regnskap):
    e = s["egne"]
    deler = [f"Selskapet rapporterer ikke til SEC. Tallene er ført inn for hånd fra årsrapporter og andre åpne kilder, og oppdateres ikke av seg selv. "
             f"Siste regnskap som er med, er per {regnskap}. Kurs og verdi er i {e['valuta']} per aksje.", e.get("merknad"),
             (e.get("engangs") or {}).get("tekst"),
             "Modellen er bare testet på S&P 500, og avkastningskravet og den evige veksten er satt etter amerikanske forhold."]
    return " ".join(d for d in deler if d)


def for_gammelt(regnskap, i_dag=None):
    """Halvårs- og årstall kommer innen omtrent 3 måneder etter periodeslutt, så etter 9 måneder skal nye tall finnes."""
    return ((i_dag or date.today()) - date.fromisoformat(regnskap)).days > 275
