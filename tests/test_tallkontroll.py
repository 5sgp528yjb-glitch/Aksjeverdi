"""Feil funnet da alle tallene ble kontrollert mot SEC i desember 2026."""
import datetime as dt
from aksjeverdi import kvalitet, sec_inputs

AAR = range(2016, 2026)


def _flyt(verdier, form="10-K", innsendt=None):
    return {"units": {"USD": [{"start": f"{a}-01-01", "end": f"{a}-12-31", "val": v, "form": form, "filed": innsendt or f"{a + 1}-02-15"}
                              for a, v in verdier.items()]}}


def _regnskap(**ekstra):
    g = {"NetCashProvidedByUsedInOperatingActivities": _flyt({a: 1e9 for a in AAR}),
         "PaymentsToAcquirePropertyPlantAndEquipment": _flyt({a: 2e8 for a in AAR}),
         "NetIncomeLoss": _flyt({a: 8e8 for a in AAR}), "Revenues": _flyt({a: 5e9 for a in AAR}),
         "EarningsPerShareDiluted": _flyt({a: 8.0 for a in AAR}),
         "WeightedAverageNumberOfDilutedSharesOutstanding": _flyt({a: 1e8 for a in AAR}), **ekstra}
    return {"facts": {"us-gaap": {k: v for k, v in g.items() if v}}}


def test_aksjer_i_millioner_rettes_ogsaa_naar_halvparten_er_feil():
    # McDonald's fra 2021: 716,4 i stedet for 716 400 000
    d = sec_inputs.inputs(_regnskap(WeightedAverageNumberOfDilutedSharesOutstanding=_flyt({a: 1e8 if a < 2021 else 100.0 for a in AAR})))
    assert all(abs(x - 100) < 1e-6 for x in d["shares"])


def test_aksjer_tusen_ganger_for_hoyt():
    assert sec_inputs._rett_skala(611497.0, 613.0) == 611.497
    assert sec_inputs._rett_skala(700.0, 100.0) == 700.0   # stor forskjell, men ikke en skalafeil


def test_utskillelse_er_ikke_splitt_naar_gamle_perioder_er_uendret():
    def cf(etter):
        post = lambda filed, v: {"start": "2023-01-01", "end": "2023-12-31", "val": v, "form": "10-K", "filed": filed}
        return {"facts": {"us-gaap": {"WeightedAverageNumberOfDilutedSharesOutstanding": {
            "units": {"shares": [post("2024-02-10", 550e6), post("2025-02-10", etter)]}}}}}
    d = dt.date(2024, 4, 1)
    assert sec_inputs.ekte_splitter(cf(550e6), [(d, 1.196)]) == []          # 3M skilte ut Solventum
    assert sec_inputs.ekte_splitter(cf(1100e6), [(d, 2.0)]) == [(d, 2.0)]
    assert sec_inputs.ekte_splitter(cf(275e6), [(d, 0.9535)]) == [(d, 0.5)]  # Honeywell: splitt og utskillelse samme dag


def test_foreldet_tall_brukes_ikke_som_siste_12_maaneder():
    gammel = _flyt({a: 5e7 for a in range(2016, 2020)})
    d = sec_inputs.inputs(_regnskap(PaymentsToAcquirePropertyPlantAndEquipment=gammel,
                                    PaymentsToAcquireOtherPropertyPlantAndEquipment=_flyt({a: 4e8 for a in range(2020, 2026)})))
    assert d["capex"][0] == 400 and d["capex"][-1] == 50   # Eli Lilly byttet merkelapp
    d = sec_inputs.inputs(_regnskap(PaymentsToAcquirePropertyPlantAndEquipment=gammel, Depreciation=_flyt({a: 3e8 for a in AAR})))
    assert d["capex"][0] == 300                            # ingen annen merkelapp: avskrivningene
    d = sec_inputs.inputs(_regnskap(EarningsPerShareDiluted=_flyt({a: 1.0 for a in range(2016, 2019)})))
    assert d["eps"][0] == 8.0                              # regnes ut fra resultatet


def test_eiendomsselskap_bruker_fortsatt_avskrivninger():
    d = sec_inputs.inputs(_regnskap(PaymentsToAcquirePropertyPlantAndEquipment=None, PaymentsForCapitalImprovements=_flyt({a: 1e7 for a in AAR}),
                                    PaymentsToAcquireRealEstate=_flyt({2025: 1e9}), Depreciation=_flyt({a: 3e8 for a in AAR})))
    assert d["capex"][0] == 300


def test_delvis_omsetning_hoppes_over():
    # General Mills fører et felleseid selskap som Revenues
    d = sec_inputs.inputs(_regnskap(RevenueFromContractWithCustomerExcludingAssessedTax=_flyt({a: 5e10 for a in AAR})))
    assert d["rev_y"][0] == 50000


def test_bare_sammenhengende_aar_og_riktig_aarstall():
    rad = lambda start, slutt: (start, slutt, 1.0, "2026-02-01", "x", "10-K")
    assert sec_inputs.regnskapsaar([rad("2025-01-01", "2025-12-31"), rad("2024-01-01", "2024-12-31"), rad("2022-01-01", "2022-12-31")]) \
        == ["2025-12-31", "2024-12-31"]
    cf = _regnskap()
    for v in cf["facts"]["us-gaap"].values():
        for x in v["units"]["USD"]:
            if x["end"] == "2025-12-31":
                x["end"] = "2026-01-03"
    assert sec_inputs.inputs(cf)["years"][:2] == [2025, 2024]


def test_siste_12_maaneder_naar_kvartalet_har_ny_merkelapp():
    kv = lambda aar, v: {"start": f"{aar}-01-01", "end": f"{aar}-09-30", "val": v, "form": "10-Q", "filed": f"{aar}-11-01"}
    cf = _regnskap(RevenueFromContractWithCustomerExcludingAssessedTax={"units": {"USD": [kv(2025, 3.7e9), kv(2026, 4.1e9)]}},
                   NetCashProvidedByUsedInOperatingActivities={"units": {"USD": _flyt({a: 1e9 for a in AAR})["units"]["USD"] + [kv(2026, 9e8), kv(2025, 7e8)]}})
    d = sec_inputs.inputs(cf)
    assert abs(d["omsetning_ttm"] - 5400) < 1e-6 and abs(d["cfo"][0] - 1200) < 1e-6


def test_kvalitetstekst_skiller_mangler_fra_daarlige_tall():
    cf = _regnskap(NetIncomeLoss=None, EarningsPerShareDiluted=None)
    k = {x["navn"][:6]: x["tekst"] for x in kvalitet.vurder(cf)["kriterier"]}
    assert "mangler" in k["Drifts"] and "underskudd" not in k["Drifts"]


def test_kjop_av_utstyr_for_utleie_er_investering():
    utleie = _flyt({a: 1e8 for a in AAR})
    d = sec_inputs.inputs(_regnskap(PaymentsToAcquireEquipmentOnLease=utleie))
    assert d["capex"] == [300] * 11                        # Caterpillar: 200 + 100, også siste 12 måneder
    d = sec_inputs.inputs(_regnskap(PaymentsToAcquireEquipmentOnLease=_flyt({2025: 1e8})))
    assert d["capex"] == [200] * 11                        # et enkelt år er en note eller et engangskjøp (General Dynamics)


def test_utleie_i_kvartalstall():
    def med_kvartal(aar, i_fjor, i_aar):
        f = _flyt({a: aar for a in AAR})
        for a, v in ((2025, i_fjor), (2026, i_aar)):
            f["units"]["USD"].append({"start": f"{a}-01-01", "end": f"{a}-06-30", "val": v, "form": "10-Q", "filed": "2026-08-01"})
        return f
    d = sec_inputs.inputs(_regnskap(NetCashProvidedByUsedInOperatingActivities=med_kvartal(1e9, 5e8, 5e8),
                                    PaymentsToAcquirePropertyPlantAndEquipment=med_kvartal(2e8, 1e8, 1.2e8),
                                    PaymentsToAcquireEquipmentOnLease=med_kvartal(1e8, 5e7, 8e7)))
    assert d["capex"][0] == 350                            # 300 + (120 + 80) − (100 + 50)


def test_egne_merkelapper_summeres_bare_naar_begge_linjene_finnes():
    from aksjeverdi import egne_merkelapper as em
    xml = """<x xmlns="http://www.xbrl.org/2003/instance" xmlns:c="http://cnh">
      <context id="a"><period><startDate>2025-01-01</startDate><endDate>2025-12-31</endDate></period></context>
      <context id="b"><period><startDate>2024-01-01</startDate><endDate>2024-12-31</endDate></period></context>
      <context id="s"><entity><segment><explicitMember dimension="d">m</explicitMember></segment></entity>
        <period><startDate>2025-01-01</startDate><endDate>2025-12-31</endDate></period></context>
      <c:Utstyr contextRef="a">500</c:Utstyr><c:Utleie contextRef="a">600</c:Utleie>
      <c:Utstyr contextRef="s">7</c:Utstyr><c:Utstyr contextRef="b">400</c:Utstyr></x>"""
    assert em.summer(xml, ({"Utstyr", "UtstyrKvartal"}, {"Utleie"})) == {("2025-01-01", "2025-12-31"): 1100.0}
    cf = {"facts": {"us-gaap": {}}}
    assert em.suppler(cf, 18230) is cf and cf == {"facts": {"us-gaap": {}}}


def test_oljeselskap_bruker_utbyggingen_som_investering():
    # Permian Resources: små kjøp av andre driftsmidler for seg, utbyggingen av feltene for seg
    d = sec_inputs.inputs(_regnskap(PaymentsToAcquirePropertyPlantAndEquipment=None,
                                    PaymentsToAcquireOtherPropertyPlantAndEquipment=_flyt({a: 1.4e7 for a in AAR}),
                                    PaymentsToExploreAndDevelopOilAndGasProperties=_flyt({a: 2e8 for a in AAR})))
    assert d["capex"][0] == 200 and d["capex"][1] == 200


def test_aksjetall_fra_for_borsnoteringen_brukes_ikke():
    # Hayward 2019: 2,5 mill. aksjer før børsnoteringen, 220 mill. etter. Kontantstrømmen per aksje ble 80 det året.
    aksjer = {a: 2.5e6 if a == 2016 else 1e8 for a in AAR}
    d = sec_inputs.inputs(_regnskap(WeightedAverageNumberOfDilutedSharesOutstanding=_flyt(aksjer),
                                    EarningsPerShareDiluted=_flyt({a: 8e8 / v for a, v in aksjer.items()})))
    assert d["shares"][-1] is None and all(abs(x - 100) < 1e-6 for x in d["shares"][:-1])
    assert kvalitet.fcf_per_aksje_aar(d)[-1] is None and abs(kvalitet.fcf_per_aksje_aar(d)[0] - 8.0) < 1e-6
