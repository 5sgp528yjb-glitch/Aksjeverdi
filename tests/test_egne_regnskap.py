from datetime import date
from aksjeverdi import egne_regnskap, kurser, screener, sec_inputs, utland


def test_tallene_er_komplette():
    for s in egne_regnskap.selskaper():
        e = s["egne"]
        lister = {k: v for k, v in e.items() if isinstance(v, list)}
        assert all(len(v) == len(e["aar"]) >= 6 for v in lister.values())
        assert e["aar"] == sorted(e["aar"], reverse=True) and s["land"] in utland.LAND
        for ni, aksjer, eps in zip(e["nettoresultat"], e["aksjer"], e["eps"]):   # fanger tastefeil
            assert abs(ni / aksjer - eps) < 0.01


def test_fri_kontantstrom_og_siste_12_maaneder():
    umi = next(s for s in egne_regnskap.selskaper() if s["ticker"] == "UMI.BR")
    cf, spl, valuta, kurs = utland.tilpass(egne_regnskap.fakta(umi["egne"]), 1, "2000-01-01", [(date(2017, 10, 16), 2.0)], {"EUR": 1.0})
    d = sec_inputs.inputs(cf, spl)
    assert (valuta, kurs, d["years"][0], len(d["years"]), d["siste_rapport"]) == ("EUR", 1.0, 2025, 10, "2026-06-30")
    assert abs(d["cfo"][0] - (1079.2 - 525 - 20.9 - 121.4)) < 1e-6   # uten gullsalget, etter leie og renter
    assert abs(d["cfo"][2] - (868.7 - 21.5 - 86.5)) < 1e-6
    assert abs(d["shares"][-1] - 219.37) < 1e-6                       # splitten i 2017 er allerede med
    assert abs(d["omsetning_ttm"] - 3689.7) < 1e-6 and abs(d["omsetning_ttm_for"] - 3447.4) < 1e-6


def test_kurs_i_euro_regnes_ikke_om(monkeypatch):
    monkeypatch.setattr(kurser, "yahoo_chart", lambda *a, **k: (17.85, [], []))
    monkeypatch.setattr(screener.edgar, "hent_fakta", lambda cik: 1 / 0)   # SEC skal ikke brukes
    rader = [screener.vurder_selskap(s, 0.2, {}) for s in egne_regnskap.selskaper()]
    assert all(r["kursvaluta"] == r["valuta"] == "EUR" for r in rader)
    for_ = [r["verdi"] for r in rader]
    monkeypatch.setattr(kurser, "yahoo_chart", lambda *a, **k: (1.2, []))
    screener.ny_valutakurs(rader)
    assert [r["verdi"] for r in rader] == for_


def test_yahoo_navn_og_alder():
    assert [kurser._yahoo_navn(t) for t in ("BRK.B", "UMI.BR", "FUR.AS", "NVO")] == ["BRK-B", "UMI.BR", "FUR.AS", "NVO"]
    assert egne_regnskap.for_gammelt("2026-06-30", date(2027, 4, 15)) and not egne_regnskap.for_gammelt("2026-06-30", date(2027, 2, 1))
