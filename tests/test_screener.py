import datetime
from aksjeverdi import modell, screener, sec_inputs, tekster


def test_faktor_splitt_etter_arkivering():
    spl = [(datetime.date(2024, 6, 10), 10.0)]
    assert sec_inputs.faktor(spl, datetime.date(2024, 3, 1)) == 10.0
    assert sec_inputs.faktor(spl, datetime.date(2024, 8, 1)) == 1.0


def test_avstand():
    assert abs(screener.avstand(80, 100) + 0.2) < 1e-9
    assert screener.avstand(None, 100) is None


def _d(fcf_vekst=0.1, opinc=100.0):
    n = 8
    years = list(range(2025, 2025 - n, -1))
    cfo = [100 * (1 + fcf_vekst) ** (n - i) for i in range(n + 1)]
    return {"years": years, "cfo": cfo, "capex": [10] * (n + 1), "sbc": [5] * (n + 1),
            "shares": [100] * (n + 1), "opinc_y": [opinc] * n, "eq_y": [300] * n,
            "debt_y": [50] * n, "cash_y": [20] * n}


def test_kvalitet_og_kjopskurs():
    k = modell.modell(_d())
    assert k["kvalitet"]
    assert abs(k["varsel"] - 0.8 * k["verdi"]) < 1e-9


def test_underskudd_gir_ikke_kvalitet():
    assert not modell.modell(_d(opinc=-10.0))["kvalitet"]


def test_varsel_bare_nye_treff():
    rad = lambda t, a: {"ticker": t, "navn": t, "kvalitet": True, "avstand": a, "kurs": 80.0,
                        "kjopskurs": 100.0, "verdi": 125.0, "regnskap": "2026-09-30"}
    forrige = {"selskaper": [rad("A", -0.1), rad("B", 0.2)]}
    na = {"selskaper": [rad("A", -0.1), rad("B", -0.05)]}
    tekst = screener.varsel(na, forrige)
    assert "<b>B</b>" in tekst and "<b>A</b>" not in tekst
    assert screener.varsel(na, na) is None


def test_tekster_maks_30_lengst_under_forst():
    sel = [{"ticker": f"T{i}", "kvalitet": True, "kjopskurs": 100, "avstand": -i / 100} for i in range(40)]
    sel.append({"ticker": "OVER", "kvalitet": True, "kjopskurs": 100, "avstand": 0.05})
    valgt = tekster.velg({"selskaper": sel})
    assert len(valgt) == 30
    assert valgt[0]["ticker"] == "T39" and "OVER" not in [r["ticker"] for r in valgt]
