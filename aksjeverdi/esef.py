"""Leser en årsrapport i det europeiske formatet ESEF: en zip-fil med rapporten som nettside, der hvert tall er merket (iXBRL).

Pakken forteller også hvilke linjer som summeres til hvilken sum. Med det kan kontantstrømmen og balansen leses linje for linje,
også når selskapet har laget egne merkelapper, og hver sum kan kontrolleres. Se norge.py for bruken.
"""
import io, re, xml.etree.ElementTree as ET, zipfile
from datetime import date, timedelta

XLINK = "{http://www.w3.org/1999/xlink}"
NETTSIDE = (".xhtml", ".html", ".htm")
MINORITET = "/minoritet"   # legges til merkelappen


def dager(start, slutt):
    return (date.fromisoformat(slutt) - date.fromisoformat(start)).days


def aapne(fil):
    """Selve pakken ligger av og til i en ny zip, ved siden av en forhåndsvisning."""
    z = zipfile.ZipFile(fil)
    for n in z.namelist():
        if n.lower().endswith((".zip", ".xbri")):
            indre = aapne(io.BytesIO(z.read(n)))
            if any(x.lower().endswith(NETTSIDE) for x in indre.namelist()):
                return indre
    return z


def tall(tekst, format):
    """Tallet slik det står i rapporten: «1 234,5» eller «1,234.5» etter formatet. None når det ikke er et tall."""
    format = format.split(":")[-1].replace("-", "").lower()
    if format in ("fixedzero", "zerodash", "numdash"):
        return 0.0
    t = re.sub(r"[\s\u00a0\u202f']", "", tekst)
    t = t.replace(".", "").replace(",", ".") if format.endswith(("commadecimal", "comma")) else t.replace(",", "")
    try:
        return float(t)
    except ValueError:
        return None


def _navn(e):
    return e.tag.rsplit("}", 1)[-1] if isinstance(e.tag, str) else ""


def _periode(kontekst):
    """(start, slutt, "") for en periode, ("", dag, "") for en dag. Gjelder tallet bare minoritetseierne i datterselskaper, er det siste
    MINORITET. None når det gjelder en annen del, f.eks. et segment."""
    del_ = [(x.text or "").split(":")[-1].strip() for x in kontekst.iter() if _navn(x) in ("explicitMember", "typedMember")]
    if del_ and del_ != ["NoncontrollingInterestsMember"]:
        return None
    del_ = MINORITET if del_ else ""
    d = {_navn(x): (x.text or "").strip() for x in kontekst.iter()}

    def dag(t):   # midnatt etter siste dag skrives av og til som neste dag kl. 00:00
        return (date.fromisoformat(t[:10]) - timedelta(days=t[11:19] == "00:00:00")).isoformat()
    if d.get("instant"):
        return "", dag(d["instant"]), del_
    return (d["startDate"][:10], dag(d["endDate"]), del_) if d.get("endDate") else None


def _summer(xml):
    """[(sum, {linje: 1 eller -1})] slik selskapet selv har satt opp regnestykkene."""
    ut = []
    for lenke in ET.fromstring(xml).iter():
        if _navn(lenke) == "calculationLink":
            sted = {x.get(XLINK + "label"): x.get(XLINK + "href").split("#")[-1].split("_", 1)[-1] for x in lenke if _navn(x) == "loc"}
            linjer = {}
            for x in lenke:
                if _navn(x) == "calculationArc":
                    linjer.setdefault(sted[x.get(XLINK + "from")], {})[sted[x.get(XLINK + "to")]] = float(x.get("weight"))
            ut += linjer.items()
    return ut


class Rapport:
    """tall: {(merkelapp, start, slutt): verdi}, der start er tom i balansen. enhet: det samme med f.eks. NOK. summer: {sum: [{linje: 1/-1}]}."""

    def __init__(self, poster, summer=()):
        """poster: (merkelapp, start, slutt, verdi, enhet, desimaler). Står et tall flere steder, vinner det mest nøyaktige."""
        self.tall, self.enhet, self.summer, nøyaktig = {}, {}, {}, {}
        for navn, start, slutt, verdi, enhet, desimaler in poster:
            n = (navn, start, slutt)
            if n not in self.tall or desimaler > nøyaktig[n]:
                self.tall[n], self.enhet[n], nøyaktig[n] = verdi, enhet, desimaler
        for sum_, linjer in summer:
            self.summer.setdefault(sum_, []).append(linjer)

    def v(self, start, slutt, *navn):
        """Første merkelapp som finnes for perioden."""
        return next((self.tall[(n, start, slutt)] for n in navn if (n, start, slutt) in self.tall), None)

    def linjer(self, sum_, start, slutt, dybde=0):
        """({linje: beløp}, rest). Delsummer deles opp videre. Beløpene har fortegnet de har i summen, og rest er 0 når de stemmer."""
        fasit, best = self.v(start, slutt, sum_), (None, None)
        if fasit is None or dybde > 4:
            return best
        for barn in self.summer.get(sum_, []):
            ut = {}
            for navn, vekt in barn.items():
                x = self.v(start, slutt, navn)
                if x is None:
                    continue
                under, rest = self.linjer(navn, start, slutt, dybde + 1)
                for k, y in (under if under and rest == 0 else {navn: x}).items():
                    ut[k] = ut.get(k, 0) + vekt * y
            if not ut:
                continue
            slingring = avrunding([fasit, *ut.values()]) * max(2, 0.6 * (len(ut) + 1))
            rest = fasit - sum(ut.values())
            feil = [k for k, x in ut.items() if x and abs(rest + 2 * x) <= slingring]
            if abs(rest) > slingring and len(feil) == 1:   # én linje er merket med feil fortegn
                ut[feil[0]] *= -1
                rest = 0
            if abs(rest) <= slingring:
                return ut, 0
            if best[1] is None or abs(rest) < abs(best[1]):
                best = ut, rest
        return best


def avrunding(verdier):
    """Hva tallene er rundet til: 1e6 når alle er hele millioner."""
    return next((e for e in (1e6, 1e5, 1e4, 1e3, 100, 10) if all(abs(x / e - round(x / e)) < 1e-6 for x in verdier)), 1)


def les(fil):
    """Rapport fra en ESEF-pakke. `fil` er en sti eller et filobjekt."""
    periode, enhet, funn, summer = {}, {}, [], []
    with aapne(fil) as z:
        for n in z.namelist():
            if n.lower().endswith((".xml", ".xsd")):
                xml = z.read(n)
                if b"calculationArc" in xml:
                    summer += _summer(xml)
            elif n.lower().endswith(NETTSIDE):
                with z.open(n) as f:
                    try:
                        elementer = [e for _, e in ET.iterparse(f)]
                    except ET.ParseError:   # forhåndsvisning uten gyldig XHTML
                        continue
                for e in elementer:
                    lok = _navn(e)
                    if lok == "context":
                        periode[e.get("id")] = _periode(e)
                    elif lok == "unit":
                        enhet[e.get("id")] = "/".join((x.text or "").strip().split(":")[-1] for x in e.iter() if _navn(x) == "measure")
                    elif lok == "nonFraction" and not any(k.endswith("}nil") for k in e.attrib):
                        v = tall("".join(e.itertext()), e.get("format") or "")
                        if v is not None:
                            v *= 10 ** int(e.get("scale") or 0) * (-1 if e.get("sign") == "-" else 1)
                            des = e.get("decimals") or "0"
                            funn.append((e.get("name").split(":")[-1], e.get("contextRef"), v, e.get("unitRef"), 99 if des == "INF" else int(des)))
    return Rapport([(navn + periode[k][2], *periode[k][:2], v, enhet.get(u, ""), des) for navn, k, v, u, des in funn if periode.get(k)], summer)
