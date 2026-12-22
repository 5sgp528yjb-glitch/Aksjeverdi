"""Lager input til modell.modell(d) fra SEC companyfacts, med siste tilgjengelige tall (TTM + hele år).

Port av bygg.inputs() fra backtesten (backtest/kode2/bygg.py), slik at screeneren og backtesten
bruker samme tall og samme regler. Forskjell: ingen punkt-i-tid-filtrering (alt som er arkivert teller).
"""
import datetime

FIELDS = {
    "cfo": ["NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets",
              "PaymentsToAcquireOilAndGasPropertyAndEquipment"],
    "sbc": ["ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"],
    "shares": ["WeightedAverageNumberOfDilutedSharesOutstanding", "WeightedAverageNumberOfShareOutstandingBasicAndDiluted",
               "WeightedAverageNumberOfSharesOutstandingBasic"],
    "eps": ["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted", "EarningsPerShareBasic"],
    "opinc": ["OperatingIncomeLoss", "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
              "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"],
    "tax": ["IncomeTaxExpenseBenefit"],
    "dep": ["DepreciationDepletionAndAmortization", "DepreciationAmortizationAndAccretionNet",
            "DepreciationAndAmortization", "Depreciation"],
    "ni": ["NetIncomeLoss", "ProfitLoss"],
    "revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
                "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet"],
    "divpaid": ["PaymentsOfDividendsCommonStock", "PaymentsOfDividends"],
    "interest": ["InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt", "InterestPaidNet",
                 "InterestExpenseOperating", "InterestAndDebtExpense", "InterestCostsIncurred", "InterestPaid",
                 "InterestIncomeExpenseNonoperatingNet", "InterestIncomeExpenseNet"],   # bare til grafen for rentedekning
    "eq": ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    # Noen selskaper (f.eks. PG, PCAR og LULU) fører bare kontanter samlet med bundne midler. Uten reservene ble kontantene 0.
    "cash": ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
             "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalentsIncludingDisposalGroupAndDiscontinuedOperations"],
    "debt_tot": ["DebtAndCapitalLeaseObligations", "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities",
                 "DebtLongtermAndShorttermCombinedAmount"],
    "debt_nc": ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations"],
    "debt_cur": ["LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent", "DebtCurrent"],
    "stb": ["ShortTermBorrowings", "CommercialPaper"],
    "ltd": ["LongTermDebt"],
}
# Netto renter er positive når selskapet tjener renter, så kostnaden er tallet med motsatt fortegn.
SNU = {"InterestIncomeExpenseNonoperatingNet", "InterestIncomeExpenseNet"}
KIND = {"shares": "avg", "eq": "inst", "cash": "inst", "debt_tot": "inst", "debt_nc": "inst",
        "debt_cur": "inst", "stb": "inst", "ltd": "inst"}

d2 = datetime.date.fromisoformat


def dur(a, b):
    return (d2(b) - d2(a)).days


def facts(cf):
    """{felt: [(start, end, val, filed, tag, form)]}. Alle tagger slås sammen, første tag vinner per periode."""
    g = cf["facts"].get("us-gaap", {})
    out = {}
    for f, tags in FIELDS.items():
        rows, seen = [], set()
        for t in tags:
            if t not in g:
                continue
            new = []
            for arr in g[t]["units"].values():
                for x in arr:
                    if x["form"].startswith("10-") and (x.get("start"), x["end"]) not in seen:
                        new.append((x.get("start"), x["end"], -x["val"] if t in SNU else x["val"], x["filed"], t, x["form"]))
            seen |= {(r[0], r[1]) for r in new}
            rows += new
        out[f] = rows
    return out


def annual_and_ttm(rows, kind):
    """kind: 'flow' (sum over periode), 'avg' (aksjer), 'inst' (balanse). Gir (ttm, {årsslutt: verdi})."""
    latest = lambda xs: sorted(xs, key=lambda r: r[3])[-1]
    if kind == "inst":
        by = {}
        for r in rows:
            by.setdefault(r[1], []).append(r)
        A = {e: latest(v)[2] for e, v in by.items()}
        last = max(A) if A else None
        return (A[last] if last else None), A
    ann = {}
    for r in rows:
        if r[0] and 350 < dur(r[0], r[1]) < 380:
            ann.setdefault(r[1], []).append(r)
    A = {e: latest(v)[2] for e, v in ann.items()}
    if not rows or not A:
        return None, A
    E = max(r[1] for r in rows if r[0]); lastA = max(A)
    if E == lastA:
        return A[lastA], A
    atE = [r for r in rows if r[0] and r[1] == E]
    if kind == "avg":
        q = [r for r in atE if dur(r[0], r[1]) < 100]
        return (latest(q)[2] if q else latest(atE)[2]), A
    ytd = [r for r in atE if abs(dur(lastA, r[0])) < 10]
    if not ytd:
        return A[lastA], A
    y = latest(ytd); L = dur(y[0], y[1])
    prev = [r for r in rows if r[0] and abs(dur(r[1], E) - 365) < 10 and abs(dur(r[0], r[1]) - L) < 10]
    if not prev:
        return A[lastA], A
    return A[lastA] + y[2] - latest(prev)[2], A


def faktor(splitter, etter, til=datetime.date(2100, 1, 1)):
    f = 1.0
    for d, r in splitter:
        if etter < d <= til:
            f *= r
    return f


def ekte_splitter(cf, splitter):
    """Fjerner «splitter» fra Yahoo som ikke ses i SEC-tallene. Yahoo fører noen ganger en utskillelse
    (spin-off) som en splitt, f.eks. Flex 1,327:1 da Nextracker ble skilt ut i 2024. En ekte splitt
    gir et hopp i antall utestående aksjer (dei) rundt splittdatoen."""
    dei = sorted((d2(x["end"]), x["val"])
                 for u in cf["facts"].get("dei", {}).get("EntityCommonStockSharesOutstanding", {}).get("units", {}).values()
                 for x in u)
    ut = []
    for d, f in splitter:
        for_ = [v for e, v in dei if d - datetime.timedelta(days=200) <= e < d]
        etter = [v for e, v in dei if d < e <= d + datetime.timedelta(days=200)]
        if for_ and etter and for_[-1] > 0 and f > 0:
            hopp = etter[0] / for_[-1]
            if abs(hopp / f - 1) > 0.25 and abs(hopp - 1) < 0.25:
                continue   # aksjeantallet endret seg ikke: ikke en ekte splitt
        ut.append((d, f))
    return ut


def _skala_aksjer(rad):
    """Noen selskaper (f.eks. ConocoPhillips før 2021) rapporterte aksjeantallet i tusen. Rett opp år som
    er rundt 1000 ganger lavere enn resten."""
    tall = sorted(x for x in rad if x)
    if len(tall) < 3:
        return rad
    median = tall[len(tall) // 2]
    return [x * 1000 if x and x < median / 300 and 0.3 < x * 1000 / median < 3 else x for x in rad]


def inputs(cf, splitter=()):
    """splitter: [(dato, forhold)] fra Yahoo. Tall arkivert før en splitt justeres til dagens aksjeenhet."""
    F = facts(cf)
    splitter = ekte_splitter(cf, splitter)

    def adj(rows, kind):
        return [(s, e, v * faktor(splitter, d2(fl)) if kind == "sh" else
                 v / faktor(splitter, d2(fl)) if kind == "ps" else v, fl, t, fm)
                for s, e, v, fl, t, fm in rows]
    S = {k: annual_and_ttm(adj(F[k], "sh" if k == "shares" else "ps" if k == "eps" else ""),
                           KIND.get(k, "flow")) for k in FIELDS}
    fy = {r[1] for r in F["cfo"] if r[5].startswith("10-K") and r[0] and 350 < dur(r[0], r[1]) < 380}
    years = sorted(fy, reverse=True)[:10]
    if not years:
        return None

    def pick(k, e, tol=12):
        A = S[k][1]
        m = [x for x in A if abs((d2(x) - d2(e)).days) <= tol]
        return A[m[0]] if m else None
    mil = lambda v: None if v is None else v / 1e6
    row = {}
    for k in ("cfo", "capex", "sbc", "shares", "eps"):
        sc = (lambda v: v) if k == "eps" else mil
        row[k] = [sc(S[k][0])] + [sc(pick(k, e)) for e in years]
    # Antall aksjer mangler (f.eks. Alphabet, som rapporterer per aksjeklasse): bruk dei:EntityCommonStockSharesOutstanding
    dei = [(x["end"], x["val"], x["filed"])
           for u in cf["facts"].get("dei", {}).get("EntityCommonStockSharesOutstanding", {}).get("units", {}).values()
           for x in u if x["form"].startswith("10-")]

    def dei_sh(e):
        tot = {}
        for en, v, fl in dei:
            if 0 <= (d2(en) - d2(e)).days <= 120:
                tot[(en, fl)] = tot.get((en, fl), 0) + v
        if not tot:
            return None
        (en, fl), v = sorted(tot.items())[0]
        return v * faktor(splitter, d2(fl))
    for i, e in enumerate(years):
        if row["shares"][i + 1] is None:
            v = dei_sh(e)
            if v:
                row["shares"][i + 1] = v / 1e6
            elif row["eps"][i + 1] and pick("ni", e):
                row["shares"][i + 1] = pick("ni", e) / 1e6 / row["eps"][i + 1]
    row["shares"] = _skala_aksjer(row["shares"])
    if row["shares"][0] is None:
        row["shares"][0] = (S["ni"][0] / 1e6 / row["eps"][0]) if (row["eps"][0] and S["ni"][0]) else row["shares"][1]
    # CAPEX mangler når selskapet brukte egen XBRL-tag: bruk avskrivninger som anslag
    for i, e in enumerate([None] + years):
        if row["capex"][i] is None:
            dv = S["dep"][0] if e is None else pick("dep", e)
            if dv is not None:
                row["capex"][i] = dv / 1e6
    row["years"] = [int(e[:4]) for e in years]
    row["eq_y"] = [mil(pick("eq", e, 5)) for e in years]

    def gjeld(e):
        t = pick("debt_tot", e, 5)
        if t is not None:
            return t
        nc, cu, sb = pick("debt_nc", e, 5), pick("debt_cur", e, 5), pick("stb", e, 5) or 0
        if nc is not None:
            return nc + (cu or 0) + sb
        lt = pick("ltd", e, 5)
        return (lt or 0) + sb + (0 if lt is not None else (cu or 0))
    row["debt_y"] = [gjeld(e) / 1e6 for e in years]
    row["cash_y"] = [(pick("cash", e, 5) or 0) / 1e6 for e in years]
    def driftsresultat(e):
        """Mangler både driftsresultat og resultat før skatt (f.eks. NVR og PulteGroup): nettoresultat + skatt."""
        v, ni, skatt = pick("opinc", e), pick("ni", e), pick("tax", e)
        return ni + skatt if v is None and ni is not None and skatt is not None else v
    row["opinc_y"] = [mil(driftsresultat(e)) for e in years]
    # Dagens vekst: omsetning siste 12 måneder mot de 12 månedene før (fra 10-Q/10-K)
    rev = adj(F["revenue"], "")
    ttm_na = annual_and_ttm(rev, "flow")[0]
    siste = max((r[1] for r in rev if r[0]), default=None)
    ttm_for = None
    if siste:
        grense = (d2(siste) - datetime.timedelta(days=300)).isoformat()
        ttm_for = annual_and_ttm([r for r in rev if r[1] <= grense], "flow")[0]
    row["omsetning_ttm"], row["omsetning_ttm_for"] = mil(ttm_na), mil(ttm_for)
    row["rev_y"] = [mil(pick("revenue", e)) for e in years]
    row["ni_y"] = [mil(pick("ni", e)) for e in years]
    row["divpaid_y"] = [mil(pick("divpaid", e)) for e in years]
    row["dep_y"] = [mil(pick("dep", e)) for e in years]
    row["interest_y"] = [mil(pick("interest", e)) for e in years]
    row["ends"] = years
    # siste rapport (10-K eller 10-Q), så du ser hvor ferske tallene er
    row["siste_rapport"] = max((r[1] for r in F["cfo"]), default=years[0])
    return row


def slaa_sammen(cf, *andre):
    """Slår sammen companyfacts fra flere SEC-numre for samme selskap (f.eks. ExxonMobil etter at et nytt
    holdingselskap tok over rapporteringen). Like perioder fra begge håndteres av annual_and_ttm (siste arkivering vinner)."""
    ut = {"entityName": cf.get("entityName"), "facts": {}}
    for kilde in (cf, *andre):
        for ns, tags in kilde.get("facts", {}).items():
            for t, v in tags.items():
                mal = ut["facts"].setdefault(ns, {}).setdefault(t, {"units": {}})
                for u, arr in v.get("units", {}).items():
                    mal["units"].setdefault(u, []).extend(arr)
    return ut
