"""Kvalitetsfilter og verdi med de backtestede reglene (modell.py), forklart på norsk.

Reglene er de samme som i backtesten 2014–2026 (tråden «Kjør bred backtest med ekte data»):
et selskap er en kvalitetsaksje bare når alle seks kriteriene er oppfylt. Verdien er en enkel
kontantstrømsverdi (9 % avkastningskrav), og kjøpskursen er verdien minus 20 % sikkerhetsmargin.
"""
from . import modell, sec_inputs
from .edgar import ManglerData

RABATT = 0.20


def _p(x):
    return "–" if x is None else f"{x:.0%}" if abs(x) >= 0.1 else f"{x:.1%}"


def _tekster(k):
    return [
        ("ok_roic", "Høy avkastning på kapitalen (ROIC minst 12 %)", f"median siste 5 år: {_p(k['roic'])}"),
        ("ok_drift", "Driftsoverskudd hvert av de siste 5 årene", "ja" if k["ok_drift"] else "ett eller flere år med underskudd"),
        ("ok_fcf", "Positiv fri kontantstrøm (høyst ett svakt år)", "ja" if k["ok_fcf"] else "for mange år uten fri kontantstrøm"),
        ("ok_vekst", "Voksende fri kontantstrøm per aksje", f"{_p(k['ghist'])} i året siste 3 år mot de 3 før"),
        ("ok_gjeld", "Moderat gjeld (under 3 års fri kontantstrøm)",
         "mer kontanter enn gjeld" if k["ok_gjeld"] and (k["gjeld_fcf"] is None or k["gjeld_fcf"] <= 0) else
         "gjeld uten fri kontantstrøm" if k["gjeld_fcf"] is None else f"{k['gjeld_fcf']:.1f} år"),
        ("ok_aksjer", "Lite utvanning (aksjeantall maks +2 % i året)",
         "ukjent" if k["utvanning"] is None else f"{'+' if k['utvanning'] > 0 else ''}{_p(k['utvanning'])} i året"),
    ]


def verdi_med_vekst(base, g):
    """Samme verdimodell som modell.py: vekst g i 5 år, gradvis ned til 3 % i år 6-10, så 3 % evig, 9 % krav."""
    if base is None or base <= 0:
        return None
    v, cf = 0, base
    for t in range(1, 11):
        gt = g if t <= 5 else g - (g - modell.G_EVIG) * (t - 5) / 5
        cf *= 1 + gt
        v += cf / (1 + modell.R_KRAV) ** t
    return v + cf * (1 + modell.G_EVIG) / (modell.R_KRAV - modell.G_EVIG) / (1 + modell.R_KRAV) ** 10


def _r(x, n=4):
    return None if x is None else round(x, n)


def historikk(d):
    """Årlige nøkkeltall for grafene på aksjesiden, eldst først."""
    ut = {k: [] for k in ("aar", "fcf_ps", "eps", "roic", "margin", "gjeld_ebitda", "rentedekning", "aksjer", "utbytte_ps")}
    n = len(d["years"])
    for i in reversed(range(n)):
        sh = d["shares"][i + 1]
        cfo, capex, sbc = d["cfo"][i + 1], d["capex"][i + 1], d["sbc"][i + 1]
        fcf = None if cfo is None else cfo - abs(capex or 0) - abs(sbc or 0)
        op, q, gj, ka = d["opinc_y"][i], d["eq_y"][i], d["debt_y"][i], d["cash_y"][i]
        ic = (q or 0) + gj - ka
        ebitda = None if op is None else op + (d["dep_y"][i] or 0)
        rente = d["interest_y"][i]
        ut["aar"].append(d["years"][i])
        ut["fcf_ps"].append(_r(fcf / sh if fcf is not None and sh else None, 3))
        ut["eps"].append(_r(d["ni_y"][i] / sh if d["ni_y"][i] is not None and sh else None, 3))
        ut["roic"].append(_r(op * (1 - modell.SKATT) / ic if op is not None and q is not None and ic > 0 else None))
        ut["margin"].append(_r(op / d["rev_y"][i] if op is not None and d["rev_y"][i] else None))
        ut["gjeld_ebitda"].append(_r((gj - ka) / ebitda if ebitda and ebitda > 0 else None, 2))
        ut["rentedekning"].append(_r(op / rente if op is not None and rente and rente > 0 else None, 1))
        ut["aksjer"].append(_r(sh, 1))
        ut["utbytte_ps"].append(_r(abs(d["divpaid_y"][i]) / sh if d["divpaid_y"][i] and sh else 0, 3))
    return ut


def scenarier(base, vekst_hist, vekst_naa):
    rader = [("Krymper 8 % i året", -0.08), ("Krymper 3 % i året", -0.03), ("Ingen vekst", 0.0), ("5 % vekst", 0.05)]
    if vekst_naa is not None:
        rader.append((f"Dagens vekst ({vekst_naa:+.1%})", min(max(vekst_naa, -0.08), modell.G_TAK)))
    if vekst_hist is not None:
        rader.append((f"Historisk vekst ({min(vekst_hist, modell.G_TAK):.0%})", min(max(vekst_hist, 0), modell.G_TAK)))
    return [{"navn": n, "vekst": g, "verdi": _r(verdi_med_vekst(base, g), 2)} for n, g in sorted(rader, key=lambda x: x[1])]


def vurder(cf, splitter=(), rabatt=RABATT):
    d = sec_inputs.inputs(cf, splitter)
    if d is None or len(d["years"]) < 6:
        raise ManglerData("trenger minst 6 hele år med regnskap")
    k = modell.modell(d, rabatt=rabatt)
    # Grahams tall: høyeste kurs Graham ville betalt (P/E 15 x P/B 1,5 = 22,5). Bare til informasjon.
    eps, ek, aksjer = d["eps"][0], d["eq_y"][0], d["shares"][0]
    bvps = ek / aksjer if ek and aksjer else None
    # Ekstra gjeldsmål, bare til informasjon (som hos Simply Wall St og kredittbyråer)
    gj, kont, op = d["debt_y"][0], d["cash_y"][0], d["opinc_y"][0]
    ebitda = op + (d["dep_y"][0] or 0) if op is not None else None
    rente = d["interest_y"][0]
    gjeld_info = {
        "gjeld_ek": gj / ek if ek and ek > 0 else None,
        "netto_gjeld_ebitda": (gj - kont) / ebitda if ebitda and ebitda > 0 else None,
        "rentedekning": op / rente if op is not None and rente and rente > 0 else None,
    }
    graham = (22.5 * eps * bvps) ** 0.5 if eps and bvps and eps > 0 and bvps > 0 else None
    # Dagens vekst = omsetningsvekst siste 12 mnd. Kjøpskursen bygger på den laveste av historisk og dagens vekst.
    a, b = d.get("omsetning_ttm"), d.get("omsetning_ttm_for")
    vekst_naa = a / b - 1 if a and b and b > 0 else None
    tak = lambda g: min(max(g or 0, 0), modell.G_TAK)
    g_naa = tak(vekst_naa) if vekst_naa is not None else k["g"]
    g_bruk = min(k["g"], g_naa)
    verdi_naa = verdi_med_vekst(k["base"], g_naa)
    verdi = verdi_med_vekst(k["base"], g_bruk)
    return {
        "kvalitet": bool(k["kvalitet"]),
        "antall_ok": k["antall_ok"],
        "kriterier": [{"navn": n, "ok": bool(k[f]), "tekst": t} for f, n, t in _tekster(k)],
        "verdi": verdi, "kjopskurs": None if verdi is None else verdi * (1 - rabatt),
        "verdi_hist": k["verdi"], "verdi_naa": verdi_naa,
        "historikk": historikk(d), "scenarier": scenarier(k["base"], k["ghist"], vekst_naa),
        "vekst": g_bruk, "vekst_hist": k["ghist"], "vekst_naa": vekst_naa, "fcf_per_aksje": k["base"], "roic": k["roic"],
        "regnskap": d["siste_rapport"], "graham_tall": graham, "eps": eps, "bok_per_aksje": bvps, **gjeld_info,
    }
