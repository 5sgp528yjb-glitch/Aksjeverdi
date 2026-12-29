"""Lager input til modell.modell(d) fra SEC companyfacts, med siste tilgjengelige tall (TTM + hele år).

Port av bygg.inputs() fra backtesten (backtest/kode2/bygg.py), slik at screeneren og backtesten
bruker samme tall og samme regler. Forskjell: ingen punkt-i-tid-filtrering (alt som er arkivert teller).
"""
import datetime, math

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
    "ni": ["NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss"],   # ProfitLoss tar med minoritetens andel (CF, OXY)
    # De to siste brukes av kraftselskaper (DTE, Xcel) og av utleiere av boliger (Camden), som mangler de vanlige
    "revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
                "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet",
                "RegulatedAndUnregulatedOperatingRevenue", "OperatingLeaseLeaseIncome"],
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
    "shares_bal": ["CommonStockSharesOutstanding"],   # reserve når antall aksjer i resultatregnskapet mangler (Hershey, GoDaddy)
}
# Investeringer ført med andre merkelapper. Brukes bare når de vanlige i FIELDS mangler for siste regnskapsår, f.eks. Eli Lilly
# siden 2022, Verizon, Gartner og Snap-on. Før ble avskrivningene, eller et flere år gammelt tall, brukt i stedet.
CAPEX_RESERVE = ["PaymentsToAcquireOtherPropertyPlantAndEquipment", "PaymentsToAcquireMachineryAndEquipment",
                 "PaymentsToExploreAndDevelopOilAndGasProperties", "PaymentsForCapitalImprovements",
                 "PaymentsToAcquireOtherProductiveAssets", "PaymentsForConstructionInProcess", "PaymentsForProceedsFromProductiveAssets"]
# Eiendomsselskaper fører kjøp og utvikling av bygg for seg, så reservene over er bare en liten del av investeringene deres.
EIENDOM = {"RealEstateInvestmentPropertyNet", "RealEstateInvestmentPropertyAtCost", "PaymentsToAcquireRealEstate",
           "PaymentsToAcquireCommercialRealEstate", "PaymentsToAcquireResidentialRealEstate", "PaymentsToDevelopRealEstateAssets"}
# Kjøp av utstyr og biler som leies ut (Caterpillar, PACCAR, Deere, General Motors). Føres på egen linje i kontantstrømmen, utenom
# de vanlige investeringene, men er en investering på samme måte. Salg av brukt utstyr trekkes ikke fra, som ellers i modellen.
UTLEIE = ["PaymentsToAcquireEquipmentOnLease", "PaymentsToAcquireLeasesHeldForInvestment"]
UTLEIE_ANDEL = 0.2   # minst så mye av de vanlige investeringene hvert av de siste 3 årene, ellers er det enkeltkjøp eller en note
# Netto renter er positive når selskapet tjener renter, så kostnaden er tallet med motsatt fortegn.
SNU = {"InterestIncomeExpenseNonoperatingNet", "InterestIncomeExpenseNet"}
KIND = {"shares": "avg", "eq": "inst", "cash": "inst", "debt_tot": "inst", "debt_nc": "inst",
        "debt_cur": "inst", "stb": "inst", "ltd": "inst", "shares_bal": "inst"}

d2 = datetime.date.fromisoformat


def dur(a, b):
    return (d2(b) - d2(a)).days


def _er_aar(a, b):
    return bool(a) and 350 < dur(a, b) < 380


def _delvis_omsetning(g):
    """{(start, slutt)} der Revenues bare er en liten del av omsetningen: samme rapport oppgir over 3 ganger så mye fra kunder
    eller leietakere. General Mills fører f.eks. et felleseid selskap som Revenues."""
    poster = lambda t: {((x.get("start"), x["end"]), x["filed"]): x["val"]
                        for arr in g.get(t, {}).get("units", {}).values() for x in arr}
    ut = set()
    for liten, stor in (("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax"),
                        ("RevenueFromContractWithCustomerExcludingAssessedTax", "OperatingLeaseLeaseIncome")):
        a, b = poster(liten), poster(stor)
        ut |= {(liten, k[0]) for k in a if k in b and b[k] > 3 * abs(a[k])}
    return ut


def _capex_reserve(g, rader, siste_aar):
    """Merkelappen investeringene er ført med når de vanlige mangler for siste regnskapsår, ellers None. Har selskapet flere av
    dem, brukes den med størst beløp det året (den første i listen ved likt beløp). Oljeselskaper som Permian Resources fører
    små kjøp av andre driftsmidler for seg og utbyggingen av feltene for seg, og det er utbyggingen som er investeringen."""
    def beløp(t):
        return max((x["val"] for arr in g.get(t, {}).get("units", {}).values() for x in arr
                    if x["form"].startswith("10-K") and x["end"] == siste_aar and _er_aar(x.get("start"), x["end"])), default=0)
    if not siste_aar or EIENDOM & set(g) or any(r[1] == siste_aar and _er_aar(r[0], r[1]) for r in rader):
        return None
    størst = max(CAPEX_RESERVE, key=beløp)
    return størst if beløp(størst) > 0 else None


def _med_utleie(g, rader, alle):
    """(rader, alle) for investeringer der kjøp av utstyr for utleie er lagt til, eller uendret når selskapet ikke driver med det.
    Perioder uten utleietall tas bort, så år og kvartaler regnes likt."""
    vanlig = FIELDS["capex"][0]
    for tag in UTLEIE:
        kjop, siste = {}, {}
        for x in sorted((x for arr in g.get(tag, {}).get("units", {}).values() for x in arr), key=lambda x: x["filed"]):
            if x.get("start") and x["form"].startswith("10-"):
                kjop[(x["start"], x["end"], x["filed"])] = siste[(x["start"], x["end"])] = x["val"]
        egne = [r for r in alle if r[4] == vanlig]
        aar = {r[1]: siste.get((r[0], r[1]), 0) / r[2] for r in egne if r[2] > 0 and _er_aar(r[0], r[1])}
        if len(aar) < 3 or any(aar[e] < UTLEIE_ANDEL for e in sorted(aar)[-3:]):
            continue
        legg_til = lambda rr: [(a, b, v + kjop.get((a, b, fl), siste[(a, b)]), fl, t, fm)
                               for a, b, v, fl, t, fm in rr if t == vanlig and (a, b) in siste]
        return legg_til(rader), legg_til(alle)
    return rader, alle


def facts(cf, alle=None):
    """{felt: [(start, end, val, filed, tag, form)]}. Alle tagger slås sammen, første tag vinner per periode.
    Gis en tom dict som `alle`, fylles den med de samme radene for alle tagger."""
    g = cf["facts"].get("us-gaap", {})
    delvis = _delvis_omsetning(g)
    out, alle = {}, {} if alle is None else alle
    alle.update({f: [] for f in FIELDS})

    def les(f, tags, rows):
        seen = {(r[0], r[1]) for r in rows}
        for t in tags:
            if t not in g:
                continue
            new = []
            for arr in g[t]["units"].values():
                for x in arr:
                    per = (x.get("start"), x["end"])
                    if not x["form"].startswith("10-") or (f in ("shares", "shares_bal") and x["val"] <= 0) \
                            or (f == "revenue" and (t, per) in delvis):
                        continue
                    rad = (*per, -x["val"] if t in SNU else x["val"], x["filed"], t, x["form"])
                    alle[f].append(rad)
                    if per not in seen:
                        new.append(rad)
            seen |= {(r[0], r[1]) for r in new}
            rows += new
        return rows
    for f, tags in FIELDS.items():
        out[f] = les(f, tags, [])
    siste_aar = max((r[1] for r in out["cfo"] if r[5].startswith("10-K") and _er_aar(r[0], r[1])), default=None)
    reserve = _capex_reserve(g, out["capex"], siste_aar)
    if reserve:
        les("capex", [reserve], out["capex"])
    out["capex"], alle["capex"] = _med_utleie(g, out["capex"], alle["capex"])
    return out


def regnskapsaar(cfo):
    """Slutten på inntil 10 sammenhengende regnskapsår, nyeste først. Et hull (selskapet byttet regnskapsår, ble skilt ut eller
    gikk konkurs) avslutter rekken, for veksten regnes per år. Samme år kan stå med to datoer (Ciena), og da brukes én av dem."""
    aar = {r[1] for r in cfo if r[5].startswith("10-K") and _er_aar(r[0], r[1])}
    if not aar:
        return []
    ut = [max(aar)]
    # Noen utenlandske selskaper har enkelte helår bare i 6-K (Genmab 2020-2022)
    kandidater = aar | {r[1] for r in cfo if _er_aar(r[0], r[1])}
    while len(ut) < 10:
        neste = [e for e in kandidater if 350 <= dur(e, ut[-1]) <= 380]
        if not neste:
            break
        ut.append(min(neste, key=lambda e: (e not in aar, abs(dur(e, ut[-1]) - 365))))
    return ut


def annual_and_ttm(rows, kind, alle=None):
    """kind: 'flow' (sum over periode), 'avg' (aksjer), 'inst' (balanse). Gir (ttm, {årsslutt: verdi}).
    alle: rader med alle merkelapper. Selskaper bytter ofte merkelapp mellom års- og kvartalsrapport, så årets og fjorårets
    periode må hentes fra samme merkelapp, ellers kan tallene bety forskjellige ting."""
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
    alle = rows if alle is None else alle
    for tag in dict.fromkeys(r[4] for r in alle):
        egne = [r for r in alle if r[4] == tag and r[0]]
        ytd = [r for r in egne if r[1] == E and abs(dur(lastA, r[0])) < 10]
        if not ytd:
            continue
        y = latest(ytd); L = dur(y[0], y[1])
        prev = [r for r in egne if abs(dur(r[1], E) - 365) < 10 and abs(dur(r[0], r[1]) - L) < 10]
        if prev:
            return A[lastA] + y[2] - latest(prev)[2], A
    return A[lastA], A


def faktor(splitter, etter, til=datetime.date(2100, 1, 1)):
    f = 1.0
    for d, r in splitter:
        if etter < d <= til:
            f *= r
    return f


def ryddig_forhold(f):
    """En ekte splitt har et enkelt forhold (2:1, 3:2, 10:1, 1:10 ...). Yahoo fører av og til en utskillelse
    som «splitt» med et skjevt forhold (Flex 1,327:1). Kursoppdateringen hopper over slike,
    og lørdagens gjennomgang bruker dem bare når SEC-tallene viser det samme hoppet i aksjeantallet."""
    if not f or f <= 0:
        return False
    for x in (f, 1 / f):
        for m in range(1, 6):
            if abs(x * m - round(x * m)) < 0.002 * m and round(x * m) > 0:
                return True
    return False


def _omregnet_antall(cf, dato, neste=None):
    """Hvor mye aksjeantallet for samme periode endret seg fra rapportene før datoen til rapportene etter. Etter en ekte splitt
    regnes gamle perioder om, så forholdet blir likt splitten. Rapporter etter neste hendelse teller ikke. None når ingen periode står i rapporter på begge sider."""
    g = cf["facts"].get("us-gaap", {})
    for tag in FIELDS["shares"]:
        for_, etter = {}, {}
        for arr in g.get(tag, {}).get("units", {}).values():
            for x in sorted(arr, key=lambda x: x["filed"]):
                if x["val"] <= 0 or not x["form"].startswith("10-"):
                    continue
                per = (x["end"], x.get("start"))
                if x["filed"] <= dato.isoformat():
                    for_[per] = x["val"]
                elif not neste or x["filed"] <= neste.isoformat():
                    etter.setdefault(per, x["val"])
        felles = set(for_) & set(etter)
        if felles:
            per = max(felles, key=lambda p: (p[0], p[1] or ""))
            return etter[per] / for_[per]
    return None


def ekte_splitter(cf, splitter):
    """Fjerner «splitter» fra Yahoo som ikke ses i SEC-tallene. Yahoo fører ofte en utskillelse (spin-off) som en splitt,
    f.eks. Flex 1,327:1 da Nextracker ble skilt ut i 2024, 3M 1,196:1 (Solventum) og Honeywell. En ekte splitt gir nytt
    aksjeantall for gamle perioder, og et hopp i antall utestående aksjer (dei) rundt splittdatoen."""
    dei = sorted((d2(x["end"]), x["val"])
                 for u in cf["facts"].get("dei", {}).get("EntityCommonStockSharesOutstanding", {}).get("units", {}).values()
                 for x in u)
    ut = []
    splitter = sorted((d, f) for d, f in splitter if f > 0)
    for i, (d, f) in enumerate(splitter):
        neste = splitter[i + 1][0] if i + 1 < len(splitter) else None
        for_ = [v for e, v in dei if d - datetime.timedelta(days=200) <= e < d]
        etter = [v for e, v in dei if d < e <= d + datetime.timedelta(days=200)]
        omregnet = _omregnet_antall(cf, d, neste)
        if omregnet and not ryddig_forhold(f) and abs(math.log(omregnet)) > 0.3:
            # Splitt og utskillelse samme dag (Honeywell 2026, Hilton 2017): bare splitten endrer aksjeantallet
            enkel = 1 / round(1 / omregnet) if omregnet < 1 else round(omregnet)
            if abs(omregnet / enkel - 1) < 0.03:
                ut.append((d, enkel))
                continue
        hopp = [omregnet, etter[0] / for_[-1] if for_ and etter and for_[-1] > 0 else None]
        # Et hopp langt fra både 1 og splitten skyldes noe annet, f.eks. bytte mellom millioner og hele aksjer
        hopp = next((h for h in hopp if h and h > 0 and min(abs(math.log(h)), abs(math.log(h / f))) < 0.5), None)
        if hopp is None:
            if ryddig_forhold(f):   # kan ikke kontrolleres: bare enkle forhold regnes som splitt
                ut.append((d, f))
        elif abs(math.log(hopp / f)) < abs(math.log(hopp)):
            ut.append((d, f))
    return ut


def _skala_aksjer(rad):
    """Noen selskaper (f.eks. ConocoPhillips før 2021) rapporterte aksjeantallet i tusen. Rett opp år som
    er rundt 1000 ganger lavere enn resten. Er et år ellers under en tidel av det nyeste antallet, er tallet fra før
    børsnoteringen (Hayward 2019: 2,5 mill. aksjer mot 220 mill. etter), og året får ikke noe aksjetall. Ellers ble
    kontantstrømmen per aksje det året mange ganger for høy, og med den snittet og verdien."""
    tall = sorted(x for x in rad if x)
    if len(tall) < 3:
        return rad
    median = tall[len(tall) // 2]
    rad = [x * 1000 if x and x < median / 300 and 0.3 < x * 1000 / median < 3 else x for x in rad]
    nyeste = next(x for x in rad if x)
    return [None if x and x < nyeste / 10 else x for x in rad]


def _rett_skala(antall, fasit):
    """Aksjeantallet skal være i hele aksjer, men noen rapporterer i tusen eller millioner (McDonald's fra 2021: 716,4), eller
    1000 ganger for høyt. Rettes når tallet er nær en faktor på 1000 eller en million fra fasiten."""
    if not antall or not fasit or 1 / 30 < antall / fasit < 30:
        return antall
    return next((antall * p for p in (1e3, 1e6, 1e-3, 1e-6) if 1 / 3 < antall * p / fasit < 3), antall)


def inputs(cf, splitter=()):
    """splitter: [(dato, forhold)] fra Yahoo. Tall arkivert før en splitt justeres til dagens aksjeenhet."""
    alle = {}
    F = facts(cf, alle)
    splitter = ekte_splitter(cf, splitter)

    def adj(rows, kind):
        return [(s, e, v * faktor(splitter, d2(fl)) if kind == "sh" else
                 v / faktor(splitter, d2(fl)) if kind == "ps" else v, fl, t, fm)
                for s, e, v, fl, t, fm in rows]
    enhet = {"shares": "sh", "shares_bal": "sh", "eps": "ps"}
    S = {k: annual_and_ttm(adj(F[k], enhet.get(k)), KIND.get(k, "flow"), adj(alle[k], enhet.get(k))) for k in FIELDS}
    years = regnskapsaar(F["cfo"])
    if not years:
        return None
    # Slutter et tall før siste regnskapsår, har selskapet byttet merkelapp. Da er «siste 12 måneder» flere år gammelt.
    for k in FIELDS:
        siste = max((r[1] for r in F[k] if r[0]), default=None)
        if KIND.get(k) != "inst" and siste and dur(siste, years[0]) > 12:
            S[k] = (None, S[k][1])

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
    def av_resultatet(i, ni):
        """Antall aksjer (mill.) som gir det rapporterte resultatet per aksje. Null når resultatet per aksje er for nær null."""
        eps = row["eps"][i]
        return ni / 1e6 / eps if ni and eps and abs(eps) >= 0.05 and ni / eps > 0 else None

    def reserve(i, e, ni):
        dei_antall, resultat = mil(dei_sh(e)), av_resultatet(i, ni)
        # Forsiden kan mangle en aksjeklasse (Anheuser-Busch InBev)
        if dei_antall and resultat and abs(row["eps"][i]) >= 0.5 and abs(dei_antall / resultat - 1) > 0.08:
            return resultat
        return dei_antall or resultat or mil(pick("shares_bal", e, 5))
    naa = max(r[1] for r in F["cfo"])
    perioder = [(i + 1, e, pick("ni", e)) for i, e in enumerate(years)] + [(0, naa, S["ni"][0])]
    for i, e, ni in perioder:   # nyeste år først, og siste 12 måneder til slutt, så den kan støtte seg på siste hele år
        if row["shares"][i] is None:
            nabo = row["shares"][1] if i == 0 else row["shares"][i - 1] if i > 1 else None
            anslag = reserve(i, e, ni)
            # Reserven kan gjelde bare én av flere aksjeklasser, så et stort hopp fra året etter brukes ikke
            row["shares"][i] = anslag if anslag and (not nabo or 1 / 3 < anslag / nabo < 3) else nabo if i == 0 else None
        else:
            row["shares"][i] = _rett_skala(row["shares"][i], av_resultatet(i, ni) or mil(dei_sh(e)) or (row["shares"][1] if i == 0 else None))
    row["shares"] = _skala_aksjer(row["shares"])
    if row["eps"][0] is None and S["ni"][0] is not None and row["shares"][0]:
        row["eps"][0] = S["ni"][0] / 1e6 / row["shares"][0]
    # CAPEX mangler når selskapet brukte egen XBRL-tag: bruk avskrivninger som anslag
    for i, e in enumerate([None] + years):
        if row["capex"][i] is None:
            dv = S["dep"][0] if e is None else pick("dep", e)
            if dv is not None:
                row["capex"][i] = dv / 1e6
    # Regnskapsår som slutter de første dagene i januar (Snap-on, Johnson & Johnson) hører til året før
    row["years"] = [(d2(e) - datetime.timedelta(days=14)).year for e in years]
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
    rev = F["revenue"]
    ttm_na = S["revenue"][0]
    siste = max((r[1] for r in rev if r[0]), default=None)
    if siste and dur(siste, years[0]) > 12:   # foreldet, se over
        ttm_na = siste = None
    ttm_for = None
    if siste:
        grense = (d2(siste) - datetime.timedelta(days=300)).isoformat()
        ttm_for = annual_and_ttm([r for r in rev if r[1] <= grense], "flow", [r for r in alle["revenue"] if r[1] <= grense])[0]
    row["omsetning_ttm"], row["omsetning_ttm_for"] = mil(ttm_na), mil(ttm_for)
    row["rev_y"] = [mil(pick("revenue", e)) for e in years]
    row["ni_y"] = [mil(pick("ni", e)) for e in years]
    row["tax_y"] = [mil(pick("tax", e)) for e in years]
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
