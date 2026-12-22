"""All rentebærende gjeld fra balansen i de fullstendige XBRL-filene til årsrapportene (10-K).

SECs companyfacts-sammendrag har bare standard us-gaap-merkelapper uten dimensjoner. Mange selskaper
(f.eks. Deere og PACCAR) fører gjelden med egne merkelapper, så den mangler der. Her leses balansen slik
den er presentert i rapporten: alle linjer som er lån, obligasjoner, sertifikater eller finansiell leasing
summeres, og summeringslinjer (som har andre gjeldslinjer under seg) telles ikke dobbelt.
"""
import json, re, xml.etree.ElementTree as ET
from collections import Counter
from .http import hent

ARKIV = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/"
MED = re.compile(r"(Debt|Borrowing|NotesPayable|LoansPayable|BankLoans|CommercialPaper|FinanceLeaseLiabilit|CapitalLeaseObligation|"
                 r"LinesOfCredit|LineOfCredit|TermLoan|SeniorNotes|ConvertibleNotes|Debentures)")
UTEN = re.compile(r"(OtherThan|Equity|OperatingAnd|AccountsPayable|BusinessAcquisition|Securit|Maturit|Capacity|Rate|TextBlock|FairValue|Face|Proceeds|Repayment|Payment|Interest|"
                  r"Covenant|Discount|Premium|Hedge|Weighted|Percent|Receivable|Expense|Extinguish|Gain|Loss|"
                  r"Schedule|Disclosure|Policy|IncreaseDecrease|DisposalGroup|Issuance|Amortiz|OperatingLease|"
                  r"Guarantee|Investment|Asset|HeldFor|Instrument|Abstract|Member|Axis|Domain|Unamortized|Costs|Enumeration)")
FORDRING = re.compile(r"(Financ\w*Receivable|Receivable\w*Financ|NotesAndLoansReceivable|NotesReceivableNet|LoansAndLeasesReceivable|"
                      r"LeaseReceivable|NetInvestmentInLease|DealerReceivable|RetailNotes|WholesaleReceivable)")
FORDRING_UTEN = re.compile(r"(Accounts|Trade|Interest|Allowance|Abstract|Member|Axis|Domain|TextBlock|Fair|Past|"
                           r"Writeoff|Recover|Enumeration|Proceeds|Payment|Increase|Gross|Unearned|Deferred|Policy|Schedule|Percent)")
# IFRS (europeiske selskaper): obligasjoner og rentebærende lån har andre navn
MED_IFRS = re.compile(MED.pattern[:-1] + r"|Bonds|LoansReceived|InterestBearingLoans|LoansFrom)")
BALANSE = re.compile(r"(BalanceSheet|FinancialPosition|FinancialCondition|StatementOfCondition)", re.I)
XL = "{http://www.w3.org/1999/xlink}"


def _navn(href):
    return href.split("#")[-1].replace("_", ":", 1)


def filer(cik, acc):
    """(instans, presentasjon, kalkulasjon) for en innsending. Nyere innsendinger har buene i .xsd-filen."""
    idx = json.loads(hent(ARKIV.format(cik=cik, acc=acc) + "index.json"))
    navn = [x["name"] for x in idx["directory"]["item"]]
    xsd = next((n for n in navn if n.endswith(".xsd")), None)
    pre = next((n for n in navn if n.endswith("_pre.xml")), None) or xsd
    cal = next((n for n in navn if n.endswith("_cal.xml")), None) or xsd
    inst = next((n for n in navn if n.endswith("_htm.xml")), None) or next(
        (n for n in navn if n.endswith(".xml") and not re.search(r"_(pre|cal|lab|def)\.xml$|FilingSummary|^R\d", n)), None)
    return inst, pre, cal


def _roller(xml, tag):
    """{rolle: [(fra, til)]} for presentasjons- eller kalkulasjonsbuer."""
    rot = ET.fromstring(xml); ut = {}
    for lenke in rot.iter():
        if not lenke.tag.endswith(tag + "Link"):
            continue
        rolle = lenke.get(XL + "role") or ""
        loc = {l.get(XL + "label"): _navn(l.get(XL + "href")) for l in lenke if l.tag.endswith("loc")}
        bue = [(loc.get(a.get(XL + "from")), loc.get(a.get(XL + "to"))) for a in lenke if a.tag.endswith(tag + "Arc")]
        ut.setdefault(rolle, []).extend(bue)
    return ut


def _balanseroller(roller):
    return [r for r in roller if BALANSE.search(r)
            and not re.search(r"Parenthetical|Detail|Narrative|Table|Polic|Schedule|Lease", r, re.I)]


def balansegjeld(inst_xml, pre_xml, cal_xml=None):
    """{dato: (sum, [linjer])} for rentebærende gjeld i balansen."""
    return balanselinjer(inst_xml, pre_xml, cal_xml, MED, UTEN)


def finansfordringer(inst_xml, pre_xml, cal_xml=None):
    """{dato: (sum, [linjer])} for utlån til kunder (finansieringsfordringer og leasingfordringer) i balansen."""
    return balanselinjer(inst_xml, pre_xml, cal_xml, FORDRING, FORDRING_UTEN)


def balanselinjer(inst_xml, pre_xml, cal_xml, med, uten):
    """{dato: (sum, [linjer])} for balansedatoene i rapporten.

    Linjer uten dimensjon brukes direkte. Fører selskapet en gjeldslinje bare fordelt på deler av konsernet
    (f.eks. Caterpillar: maskiner og finansieringsarm hver for seg), summeres delene som vises i balansen.
    """
    pre = _roller(pre_xml, "presentation")
    roller = _balanseroller(pre)
    linjer = {x for r in roller for par in pre[r] for x in par if x}
    ifrs = any(n.startswith("ifrs-full:") for n in linjer)
    if ifrs and med is MED:
        med = MED_IFRS

    def treff(n):
        lok = n.split(":")[1]
        if ifrs:
            lok = re.sub(r"Interest-?[Bb]earing", "InterestBearing", lok)
            if med is FORDRING and re.search(r"FinancialReceivable|Prepayment", lok):   # ikke utlån til kunder
                return False
        return med.search(lok) and not uten.search(lok.replace("InterestBearing", "") if ifrs else lok)
    gjeld = {n for n in linjer if ":" in n and treff(n)}
    medlemmer = {n for n in linjer if n.endswith("Member")}
    foreldre = set()
    kilder = [pre[r] for r in roller]
    if cal_xml:
        cal = _roller(cal_xml, "calculation"); kilder += [cal[r] for r in _balanseroller(cal)]
    for buer in kilder:
        for fra, til in buer:
            if fra in gjeld and til in gjeld:
                foreldre.add(fra)
    tell = {n.split(":")[1]: n for n in gjeld - foreldre}
    rot = ET.fromstring(inst_xml)
    kontekst = {}
    for c in rot.iter():
        if not c.tag.endswith("}context"):
            continue
        inst = [e.text for e in c.iter() if e.tag.endswith("instant")]
        if not inst:
            continue
        dim = [(e.get("dimension"), (e.text or "").strip()) for e in c.iter() if e.tag.endswith("explicitMember")]
        if any(e.tag.endswith("typedMember") for e in c.iter()) or len(dim) > 1:
            continue
        kontekst[c.get("id")] = (inst[0].strip(), dim[0] if dim else None)
    enheter = Counter(f.get("unitRef") for f in rot if f.get("unitRef"))   # noen viser også en omregning til dollar
    uten_dim, med_dim, enhet = {}, {}, {}
    for f in rot:
        ns, _, lok = f.tag[1:].partition("}")
        if lok not in tell or f.get("contextRef") not in kontekst or not (f.text or "").strip():
            continue
        if tell[lok].startswith("us-gaap") != ("fasb.org/us-gaap" in ns):
            continue
        try:
            v = float(f.text)
        except ValueError:
            continue
        d, dim = kontekst[f.get("contextRef")]
        if dim is None:
            k, u = (d, tell[lok]), f.get("unitRef")
            if k in uten_dim and enheter[u] < enheter[enhet[k]]:
                continue
            uten_dim[k], enhet[k] = v, u
        elif dim[1] in medlemmer:
            med_dim.setdefault((d, tell[lok]), {}).setdefault(dim[0], {})[dim[1]] = v
    for k, akser in med_dim.items():
        if k not in uten_dim:
            akse = max(akser.values(), key=len)
            uten_dim[k] = sum(akse.values())
    ut = {}
    for (d, n), v in uten_dim.items():
        s, l = ut.get(d, (0.0, []))
        ut[d] = (s + v, l + [(n, v)])
    return {d: (s, sorted(l)) for d, (s, l) in ut.items()}


def les(cik, acc):
    """(gjeld, fordringer) som {dato: (sum, linjer)} for en innsending, eller ({}, {}) om filene mangler."""
    inst, pre, cal = filer(cik, acc)
    if not inst or not pre:
        return {}, {}
    b = ARKIV.format(cik=cik, acc=acc)
    x = (hent(b + inst), hent(b + pre), hent(b + cal) if cal and cal != pre else None)
    if x[2] is None and cal:
        x = (x[0], x[1], x[1])
    return balansegjeld(*x), finansfordringer(*x)


def ti_k(cik, fra_aar=2010):
    """Alle 10-K (dato, aksesjonsnummer) fra submissions-APIet, eldste med."""
    sub = json.loads(hent(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json"))
    deler = [sub["filings"]["recent"]] + [json.loads(hent("https://data.sec.gov/submissions/" + f["name"]))
                                         for f in sub["filings"].get("files", [])]
    ut = []
    for r in deler:
        for f, d, a in zip(r["form"], r["filingDate"], r["accessionNumber"]):
            if f in ("10-K", "10-K405", "10-KT") and d[:4] >= str(fra_aar):
                ut.append((d, a.replace("-", "")))
    return sorted(set(ut))


# Andel av utlånene til kunder (finansieringsarmen) som trekkes fra gjelden. Kompromiss: tapene har vært små
# (Cat Financial 1 % i 2009), men gjelden må refinansieres selv i en kredittkrise. Backtestet 2014-2026 med
# 0, 50, 65 og 100 %: forskjellene var innenfor støyen.
FRADRAG = 0.65


def siste_10k(cf, n=3):
    """De n nyeste årsrapportene (innsendt, aksesjonsnummer uten bindestrek) fra companyfacts."""
    sett = set()
    for tags in cf.get("facts", {}).values():
        for v in tags.values():
            for arr in v.get("units", {}).values():
                for x in arr:
                    if x.get("form", "").startswith(("10-K", "20-F", "40-F")) and x.get("accn"):
                        sett.add((x["filed"], x["accn"].replace("-", "")))
    return sorted(sett)[-n:]


def oppdater(lager, ticker, ciker, cf, n=3):
    """Leser gjeld og fordringer fra de nyeste årsrapportene som mangler i lageret {ticker: {acc: post}}.
    ciker: selskapets SEC-numre, det nåværende først (rapportene ligger under ett av dem)."""
    rap = lager.setdefault(ticker, {})
    for filed, acc in siste_10k(cf, n):
        if acc in rap:
            continue
        for cik in ciker:
            try:
                g, f = les(cik, acc)
            except Exception as e:
                feil = e
                continue
            rap[acc] = {"f": filed, "g": {d: round(v[0] / 1e6, 1) for d, v in g.items()},
                        "r": {d: round(v[0] / 1e6, 1) for d, v in f.items()}}
            break
        else:
            print(f"  årsrapport {ticker} {acc}: {feil}")
    return list(rap.values())


def juster(d, rapporter, andel=FRADRAG):
    """Bytter gjelden per årsslutt i d (mill. USD) med den største av standardtallet og all gjeld i balansen,
    minus andelen av utlånene til kunder. Gir (gjeld før fradrag, fradrag) for siste år."""
    from datetime import date
    info = (None, 0.0)
    for i, e in enumerate(d["ends"]):
        ed = date.fromisoformat(e)
        naer = lambda felt: [x for post in rapporter for dt, x in post.get(felt, {}).items()
                             if abs((date.fromisoformat(dt.strip()) - ed).days) <= 7]
        g, f = max(naer("g"), default=0.0), max(naer("r"), default=0.0)
        gj = max(d["debt_y"][i] or 0, g)
        fr = andel * min(f, gj)
        d["debt_y"][i] = gj - fr
        if i == 0:
            info = (gj, fr)
    return info
