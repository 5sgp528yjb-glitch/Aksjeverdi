"""Ny modell: kvalitetsfilter + enkel DCF + kursvarsel. Samme regler som malen «Kvalitet og kursvarsel mal.xlsx».
Ren Python, ingen avhengigheter. Bruk: k = modell(d, rabatt=0.20)
Input d (mill. USD / mill. aksjer / USD pr aksje; lag den med bygg.inputs(tk, cik, cutoff, splitter) fra SEC companyfacts):
  lister med TTM først, så hele år nyeste først (lengde n+1):  cfo, capex, sbc, shares
  lister med hele år nyeste først (lengde n):  years, opinc_y, eq_y, debt_y, cash_y
Output k: kvalitet (True/False), ok_roic, ok_drift, ok_fcf, ok_vekst, ok_gjeld, ok_aksjer (begrunnelse),
  roic, ghist, gjeld_fcf, utvanning, base (FCF pr aksje), g, verdi, varsel (= verdien minus sikkerhetsmargin).
Kursvarselet gjelder bare når kvalitet er True, og skal regnes på nytt etter hver kvartalsrapport.
"""
import statistics as st
R_KRAV, G_EVIG, G_TAK, SKATT = 0.09, 0.03, 0.15, 0.21
# Tak når lang vekst ikke kan måles (under 6 år med fri kontantstrøm): da brukes bare kort vekst. Lavere tak når
# omsetningen samtidig har hoppet over 30 % på ett år, for da kan den korte veksten skyldes et oppkjøp.
G_TAK_KORT, G_TAK_KORT_HOPP = 0.10, 0.05
def avg(v): v = [x for x in v if x is not None]; return sum(v) / len(v) if v else None
def snitt3(v):
    """Snittet av en periode på 3 år. Ett tomt år tåles, to gjør ikke. Brukes likt for kort og lang vekst."""
    return avg(v) if sum(x is not None for x in v) >= 2 else None
def etter_skatt(d, i):
    """Driftsresultatet etter skatt for år i. Vanligvis 21 % skatt. Har d «skatt_y» (oljeselskaper på norsk sokkel), brukes
    skattekostnaden i regnskapet det året, eller satsen i «skatt» når den mangler."""
    op = d["opinc_y"][i]
    if "skatt_y" in d and d["skatt_y"][i] is not None: return op - d["skatt_y"][i]
    return op * (1 - d.get("skatt", SKATT))
def modell(d, rabatt=0.20):
    n = len(d["years"])
    fcf = [None if d["cfo"][i] is None else d["cfo"][i] - abs(d["capex"][i] or 0) - abs(d["sbc"][i] or 0) for i in range(n + 1)]
    fps = [None if (fcf[i] is None or not d["shares"][i]) else fcf[i] / d["shares"][i] for i in range(n + 1)]
    A = fps[1:]   # hele år, nyeste først
    roic = []
    for i in range(min(5, n)):
        op, q = d["opinc_y"][i], d["eq_y"][i]
        if op is None or q is None: roic.append(None); continue
        ic = q + d["debt_y"][i] - d["cash_y"][i]
        roic.append(etter_skatt(d, i) / ic if ic > 0 else (1.0 if op > 0 else -1.0))
    k = {}
    rr = [x for x in roic if x is not None]
    k["roic"] = st.median(rr) if rr else None
    k["ok_roic"] = k["roic"] is not None and k["roic"] >= 0.12
    ops = [x for x in d["opinc_y"][:5] if x is not None]
    k["ok_drift"] = len(ops) >= 4 and all(x > 0 for x in ops)
    f5 = [x for x in fcf[1:6] if x is not None]
    k["ok_fcf"] = len(f5) >= 4 and sum(x > 0 for x in f5) >= len(f5) - 1 and (fcf[0] or 0) > 0
    ny, gml = snitt3(A[0:3]), (snitt3(A[3:6]) if n >= 6 else None)   # krever minst 6 hele år
    k["ghist"] = ((ny / gml) ** (1/3) - 1) if (ny and gml and ny > 0 and gml > 0) else None
    k["ok_vekst"] = ny is not None and gml is not None and ny > gml
    nd = d["debt_y"][0] - d["cash_y"][0]; f3 = avg(fcf[1:4])
    k["gjeld_fcf"] = nd / f3 if f3 and f3 > 0 else None
    k["ok_gjeld"] = nd <= 0 or (k["gjeld_fcf"] is not None and k["gjeld_fcf"] <= 3)
    sh = [x for x in d["shares"][1:6] if x]
    k["utvanning"] = (sh[0] / sh[-1]) ** (1 / (len(sh) - 1)) - 1 if len(sh) >= 3 else None
    k["ok_aksjer"] = k["utvanning"] is not None and k["utvanning"] <= 0.02
    k["kvalitet"] = all(k[x] for x in ("ok_roic","ok_drift","ok_fcf","ok_vekst","ok_gjeld","ok_aksjer"))
    k["antall_ok"] = sum(k[x] for x in ("ok_roic","ok_drift","ok_fcf","ok_vekst","ok_gjeld","ok_aksjer"))
    # Verdi: normalisert FCF pr aksje, vekst i 5 år, gradvis ned til 3 % i år 6-10, deretter 3 % evig, diskontert med 9 %
    base = avg([fps[0], A[0] if n else None, A[1] if n > 1 else None])
    g = min(max(k["ghist"] or 0, 0), G_TAK)
    k["base"], k["g"] = base, g
    if base is None or base <= 0: k["verdi"] = None; k["varsel"] = None; return k
    v, cf = 0, base
    for t in range(1, 11):
        gt = g if t <= 5 else g - (g - G_EVIG) * (t - 5) / 5
        cf *= 1 + gt; v += cf / (1 + R_KRAV) ** t
    v += cf * (1 + G_EVIG) / (R_KRAV - G_EVIG) / (1 + R_KRAV) ** 10
    k["verdi"] = v; k["varsel"] = v * (1 - rabatt)
    return k
