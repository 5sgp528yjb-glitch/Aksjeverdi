"""Innsidehandel siste 12 måneder fra SEC Form 4. Bare til informasjon, ikke et filter.

Teller bare åpne markedskjøp (kode P) og salg (kode S). Salg under en forhåndsavtalt plan (regel 10b5-1)
skilles ut, fordi de er bestemt måneder i forveien og sier lite om hva ledelsen mener nå.
"""
import json, sys, time
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from .http import hent

SUB = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
DOK = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{doc}"
MAKS_MELDINGER = 400   # Accenture hadde 243 meldinger på ett år i desember 2026, flest av alle


def _tall(el, sti):
    try:
        return float(el.findtext(sti) or 0)
    except ValueError:
        return 0.0


def les_form4(xml, cik=None):
    """Handlene i én Form 4. Med cik telles bare handler i selskapets egne aksjer: selskapets liste over meldinger
    tar også med meldinger der selskapet selv handler aksjer i et annet selskap (Gilead som solgte Arcus i 2026)."""
    r = ET.fromstring(xml)
    utsteder = (r.findtext(".//issuer/issuerCik") or "").strip()
    if cik is not None and utsteder and int(utsteder) != int(cik):
        return []
    navn = r.findtext(".//reportingOwner/reportingOwnerId/rptOwnerName") or ""
    rolle = r.findtext(".//reportingOwnerRelationship/officerTitle") or (
        "styremedlem" if (r.findtext(".//reportingOwnerRelationship/isDirector") or "").strip() in ("1", "true") else "")
    tekst = xml.decode("utf-8", "ignore") if isinstance(xml, bytes) else xml
    plan = (r.findtext(".//aff10b5One") or "").strip() in ("1", "true") or "10b5-1" in tekst
    ut = []
    for t in r.findall(".//nonDerivativeTransaction"):
        kode = t.findtext(".//transactionCoding/transactionCode")
        if kode not in ("P", "S"):
            continue
        n = _tall(t, ".//transactionShares/value")
        p = _tall(t, ".//transactionPricePerShare/value")
        ut.append({"dato": t.findtext(".//transactionDate/value", "")[:10], "navn": navn.title(), "rolle": rolle,
                   "type": "kjøp" if kode == "P" else "salg", "beloep": n * p, "plan": plan})
    return ut


def innside(cik, dager=365):
    """{'kjop', 'salg', 'salg_plan', 'salg_uten_plan', 'storste': [...], 'ufullstendig', 'fra'} i dollar siste 12 mnd.
    Har et selskap over MAKS_MELDINGER, er tallene ufullstendige: da er bare de nyeste lest, tilbake til datoen i 'fra'."""
    fra = (date.today() - timedelta(days=dager)).isoformat()
    s = json.loads(hent(SUB.format(cik=cik)))["filings"]["recent"]
    handler = []
    antall, fra_lest = 0, None
    for form, dato, acc, doc in zip(s["form"], s["filingDate"], s["accessionNumber"], s["primaryDocument"]):
        if form != "4" or dato < fra:
            continue
        antall += 1
        if antall > MAKS_MELDINGER:
            break
        fra_lest = dato
        try:
            handler += les_form4(hent(DOK.format(cik=cik, acc=acc.replace("-", ""), doc=doc.split("/")[-1])), cik)
        except Exception as e:
            print(f"  Form 4 {acc}: {e}", file=sys.stderr)
        time.sleep(0.11)
    kjop = sum(h["beloep"] for h in handler if h["type"] == "kjøp")
    salg_plan = sum(h["beloep"] for h in handler if h["type"] == "salg" and h["plan"])
    salg = sum(h["beloep"] for h in handler if h["type"] == "salg")
    storste = sorted(handler, key=lambda h: -h["beloep"])[:5]
    return {"kjop": kjop, "salg": salg, "salg_plan": salg_plan, "salg_uten_plan": salg - salg_plan,
            "netto": kjop - salg, "storste": storste, "ufullstendig": antall > MAKS_MELDINGER,
            "fra": fra_lest}
