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
    return {
        "kvalitet": bool(k["kvalitet"]),
        "antall_ok": k["antall_ok"],
        "kriterier": [{"navn": n, "ok": bool(k[f]), "tekst": t} for f, n, t in _tekster(k)],
        "verdi": k["verdi"], "kjopskurs": k["varsel"],
        "vekst": k["g"], "vekst_hist": k["ghist"], "fcf_per_aksje": k["base"], "roic": k["roic"],
        "regnskap": d["siste_rapport"], "graham_tall": graham, "eps": eps, "bok_per_aksje": bvps, **gjeld_info,
    }
