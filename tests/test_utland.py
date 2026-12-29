import datetime as dt
from aksjeverdi import bransjer, kurser, screener, sec_inputs, tekster, utland


def _post(aar, val, innsendt=None, **k):
    return {"start": f"{aar}-01-01", "end": f"{aar}-12-31", "val": val, "filed": innsendt or f"{aar + 1}-03-01", "form": "20-F", "accn": "1", **k}


def _balanse(aar, val):
    p = _post(aar, val)
    del p["start"]
    return p


AAR = range(2018, 2026)


def _ifrs(valuta="DKK", **ekstra):
    penger = lambda v: {"units": {valuta: [_post(a, v) for a in AAR]}}
    g = {"CashFlowsFromUsedInOperatingActivities": penger(1000e6),
         "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities": penger(200e6),
         "PurchaseOfIntangibleAssetsClassifiedAsInvestingActivities": penger(50e6),
         "PaymentsOfLeaseLiabilitiesClassifiedAsFinancingActivities": penger(30e6),
         "InterestPaidClassifiedAsFinancingActivities": penger(20e6),
         "ProfitLossFromOperatingActivities": penger(900e6), "ProfitLossAttributableToOwnersOfParent": penger(700e6),
         "Revenue": penger(3000e6), "AdjustedWeightedAverageShares": {"units": {"shares": [_post(a, 400e6) for a in AAR]}},
         "DilutedEarningsLossPerShare": {"units": {valuta + "/shares": [_post(a, 1.75) for a in AAR]}},
         "EquityAttributableToOwnersOfParent": {"units": {valuta: [_balanse(a, 2000e6) for a in AAR]}},
         "Borrowings": {"units": {valuta: [_balanse(a, 500e6) for a in AAR]}}}
    g.update(ekstra)
    return {"facts": {"ifrs-full": g}}


def test_ifrs_blir_dollar_og_adr():
    cf, spl, valuta, kurs = utland.tilpass(_ifrs(), 4, "2026-03-01", [], {"DKK": 0.15})
    d = sec_inputs.inputs(cf, spl)
    assert (valuta, kurs, len(d["years"])) == ("DKK", 0.15, 8)
    assert abs(d["cfo"][1] - (1000 - 30 - 20) * 0.15) < 1e-9      # leie og renter er trukket fra
    assert abs(d["capex"][1] - (200 + 50) * 0.15) < 1e-9
    assert d["shares"][1] == 100 and abs(d["eps"][1] - 1.75 * 0.15 * 4) < 1e-9
    assert abs(d["debt_y"][0] - 75) < 1e-9 and abs(d["eq_y"][0] - 300) < 1e-9


def test_omregning_til_dollar_i_rapporten_brukes_ikke():
    cf = _ifrs()
    cf["facts"]["ifrs-full"]["CashFlowsFromUsedInOperatingActivities"]["units"]["USD"] = [_post(2025, 1.0)]
    ut, _, valuta, _ = utland.tilpass(cf, 1, "2026-03-01", [], {"DKK": 0.15})
    assert valuta == "DKK"
    assert abs(sec_inputs.inputs(ut)["cfo"][1] - 950 * 0.15) < 1e-9


def test_endret_adr_forhold_er_ikke_splitt():
    aksjer = lambda for_, etter: {"AdjustedWeightedAverageShares": {"units": {"shares": [
        _post(2023, for_, "2024-03-01"), _post(2023, etter, "2025-03-01")]}}}
    dato = dt.date(2024, 6, 1)
    assert utland.splitt_uten_nye_aksjer(_ifrs(**aksjer(400e6, 400e6)), dato, 2.0) is True
    assert utland.splitt_uten_nye_aksjer(_ifrs(**aksjer(400e6, 800e6)), dato, 2.0) is False
    # forholdet i listen er fra etter endringen: ingen justering
    _, spl, _, _ = utland.tilpass(_ifrs(**aksjer(400e6, 400e6)), 4, "2026-03-01", [(dato, 2.0)], {"DKK": 0.15})
    assert spl == []
    # helt fersk splitt, ingen rapport etterpå: alle tall justeres
    ny = dt.date(2026, 9, 1)
    cf, spl, _, _ = utland.tilpass(_ifrs(), 4, "2026-03-01", [(ny, 2.0)], {"DKK": 0.15})
    assert spl == [(ny, 2.0)] and sec_inputs.inputs(cf, spl)["shares"][1] == 200


def test_rederi_uten_skipskjop_faar_avskrivninger_som_investering():
    dep = {"DepreciationAndAmortisationExpense": {"units": {"USD": [_post(a, 300e6) for a in AAR]}}}
    cf = utland.tilpass(_ifrs("USD", **dep), 1, "2026-03-01", [], {}, skip=True)[0]
    assert sec_inputs.inputs(cf)["capex"][1] == 300


def test_listen_er_gyldig():
    from aksjeverdi import universe
    alle = utland.selskaper()
    assert len({s["ticker"] for s in alle}) == len(alle) == len({s["cik"] for s in alle})
    assert all(s["aksjer_per_adr"] > 0 and s["land"] in utland.LAND for s in alle)
    assert alle[0]["cik"] not in {s["cik"] for s in utland.selskaper(utelat={alle[0]["cik"]})}
    kanada = [s for s in alle if s["land"] == "CA"]
    assert len(kanada) > 150 and all(s["aksjer_per_adr"] == 1 for s in kanada) and utland.hjemland()[1397187] == "CA"   # Lululemon
    usa = universe.usa()
    utelatt = {x["ticker"]: x["utelatt"] for x in usa if x.get("utelatt")}
    assert set(utelatt) == set(universe.UTELATT) and all(len(t) > 40 for t in utelatt.values())   # alle finnes, med grunn
    assert len(usa) > 900 and len({s["ticker"] for s in usa}) == len(usa) == len({s["cik"] for s in usa})
    assert not {s["cik"] for s in usa} & {s["cik"] for s in alle} and not {s["ticker"] for s in usa} & {s["ticker"] for s in alle}
    for s in alle + usa:   # sektor og bransje vises på norsk, og finansselskaper er ikke med i de nye listene
        assert s["sektor"] in bransjer.SEKTOR and (s["bransje"] in bransjer.BRANSJE or s["sektor"] == "Financials"), s["ticker"]
    assert all(s["sektor"] != "Financials" for s in usa + kanada)


def test_ny_valutakurs_endrer_verdien_daglig(monkeypatch):
    monkeypatch.setattr(kurser, "yahoo_chart", lambda t, *a, **k: (0.18, []))
    monkeypatch.setattr(kurser, "kurser", lambda tickere, splitter=None: {t: 50.0 for t in tickere})
    rad = {"kvalitet": True, "verdi": 100.0, "kjopskurs": 80.0, "advarsler": []}
    data = {"screenet": "2026-12-19", "selskaper": [{**rad, "ticker": "NVO", "valuta": "DKK", "valutakurs": 0.15}, {**rad, "ticker": "US"}]}
    nvo, us = screener.kursoppdatering(data)["selskaper"]
    assert abs(nvo["verdi"] - 120) < 1e-9 and nvo["valutakurs"] == 0.18 and us["verdi"] == 100.0


def test_europeiske_faar_ikke_automatisk_tekst():
    r = {"kvalitet": True, "kjopskurs": 100, "avstand": -0.3}
    data = {"selskaper": [{**r, "ticker": "US"}, {**r, "ticker": "NVO", "land": "Danmark"}]}
    assert [x["ticker"] for x in tekster.velg(data)] == ["US"]
    assert [x["ticker"] for x in tekster.velg(data, "NVO")] == ["NVO"]


def test_europeiske_i_sp500_faar_automatisk_tekst():
    r = {"kvalitet": True, "kjopskurs": 100, "avstand": -0.3}
    data = {"indekser": ["S&P 500", "Nasdaq-100"], "selskaper": [
        {**r, "ticker": "ACN", "land": "Irland", "indekser": ["S&P 500"]}, {**r, "ticker": "NVO", "land": "Danmark"},
        {**r, "ticker": "MIDT"}, {**r, "ticker": "ASML", "land": "Nederland", "indekser": ["Nasdaq-100"]}]}
    assert [x["ticker"] for x in tekster.velg(data)] == ["ACN"]   # ikke amerikanske utenfor S&P 500 (usa.csv) eller Nasdaq-100 alene
