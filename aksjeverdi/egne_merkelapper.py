"""Investeringer som selskapet fører med egne XBRL-merkelapper, og som derfor mangler i SECs companyfacts-sammendrag.

Gjelder utleieselskaper der kjøp av utstyr for utleie er en stor del av investeringene. Uten disse tallene brukte modellen
avskrivningene som anslag, og de er mye lavere. Tallene leses fra de fullstendige XBRL-filene til årsrapportene og siste
kvartalsrapport, og legges inn i sammendraget som vanlige investeringer.
"""
import xml.etree.ElementTree as ET
from . import xbrl_gjeld
from .http import hent

INVESTERING = "PaymentsToAcquirePropertyPlantAndEquipment"
# SEC-nummer: linjene i kontantstrømmen som til sammen er investeringene. En linje kan ha ulike merkelapper i års- og kvartalsrapport.
SELSKAPER = {
    1567094: ({"ExpendituresForPropertyPlantAndEquipmentNetOfAssetsUnderLeaseOrSoldWithBuyBack",   # CNH
               "ExpendituresForPropertyPlantAndEquipmentAndIntangibleAssets"},
              {"ExpendituresForAssetsUnderLeaseOrSoldWithBuyBack"}),
    1067701: ({"PaymentsToAcquirePropertySubjectToOrAvailableForOperatingLease"},                  # United Rentals
              {"PaymentsToAcquirePropertyPlantAndEquipmentAndIntangibleAssets"}),
}


def summer(inst_xml, linjer):
    """{(start, slutt): sum} for periodene der alle linjene er oppgitt for hele konsernet."""
    rot = ET.fromstring(inst_xml)
    perioder = {}
    for c in rot.iter():
        if c.tag.endswith("}context") and not any(e.tag.endswith(("explicitMember", "typedMember")) for e in c.iter()):
            p = {e.tag.rsplit("}", 1)[-1]: (e.text or "").strip() for e in c.iter()}
            if p.get("startDate") and p.get("endDate"):
                perioder[c.get("id")] = (p["startDate"], p["endDate"])
    funn = {}
    for f in rot:
        navn = f.tag.rsplit("}", 1)[-1]
        nr = next((i for i, navnene in enumerate(linjer) if navn in navnene), None)
        if nr is not None and f.get("contextRef") in perioder and (f.text or "").strip():
            funn.setdefault(perioder[f.get("contextRef")], {})[nr] = abs(float(f.text))
    return {per: sum(v.values()) for per, v in funn.items() if len(v) == len(linjer)}


def rapporter(cf):
    """Siste årsrapport og hver tredje før den (hver har tre år) så lenge modellen ser tilbake, og siste kvartalsrapport hvis den er nyere."""
    sett = {}
    for arr in cf["facts"].get("us-gaap", {}).get("NetCashProvidedByUsedInOperatingActivities", {}).get("units", {}).values():
        for x in arr:
            if x.get("accn") and x["form"] in ("10-K", "10-Q"):
                sett[x["accn"]] = (x["filed"], x["form"], x["accn"])
    aar = sorted((r for r in sett.values() if r[1] == "10-K"), reverse=True)
    kvartal = max((r for r in sett.values() if r[1] == "10-Q"), default=None)
    return aar[:10:3] + ([kvartal] if kvartal and (not aar or kvartal > aar[0]) else [])


def suppler(cf, cik):
    """Legger inn investeringene for selskapene i SELSKAPER. Andre selskaper er uendret."""
    linjer = SELSKAPER.get(int(cik))
    if not linjer:
        return cf
    poster = []
    for filed, form, accn in rapporter(cf):
        acc = accn.replace("-", "")
        inst = xbrl_gjeld.filer(cik, acc)[0]
        if inst:
            sum_ = summer(hent(xbrl_gjeld.ARKIV.format(cik=cik, acc=acc) + inst), linjer)
            poster += [{"start": a, "end": b, "val": v, "form": form, "filed": filed, "accn": accn} for (a, b), v in sum_.items()]
    if poster:   # den vanlige merkelappen gjelder hos United Rentals bare utstyr som ikke leies ut, så den byttes ut
        cf["facts"]["us-gaap"][INVESTERING] = {"units": {"USD": poster}}
    return cf
