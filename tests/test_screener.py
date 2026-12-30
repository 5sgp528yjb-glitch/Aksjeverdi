import datetime
import json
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
    na = {"selskaper": [rad("A", -0.1), rad("B", -0.05), rad("NY", -0.3)]}
    tekst = screener.varsel(na, forrige)
    assert "<b>B</b>" in tekst and "<b>A</b>" not in tekst and "<b>NY</b>" not in tekst   # nye i screeneren varsles ikke
    assert screener.varsel(na, na) is None


def test_tekster_maks_30_lengst_under_forst():
    sel = [{"ticker": f"T{i}", "kvalitet": True, "kjopskurs": 100, "avstand": -i / 100} for i in range(40)]
    sel.append({"ticker": "OVER", "kvalitet": True, "kjopskurs": 100, "avstand": 0.05})
    valgt = tekster.velg({"selskaper": sel})
    assert len(valgt) == 30
    assert valgt[0]["ticker"] == "T39" and "OVER" not in [r["ticker"] for r in valgt]


def test_splitt_etter_gjennomgang_justerer_kjopskurs(monkeypatch):
    import datetime as dt
    from aksjeverdi import kurser

    def falske_kurser(tickers, splitter=None):
        splitter["X"] = [(dt.date(2026, 12, 10), 10.0), (dt.date(2026, 1, 5), 2.0)]
        return {"X": 15.0}
    monkeypatch.setattr(kurser, "kurser", falske_kurser)
    data = {"screenet": "2026-12-05T06:00:00Z", "selskaper": [
        {"ticker": "X", "kvalitet": True, "verdi": 200.0, "kjopskurs": 160.0, "advarsler": []}]}
    r = screener.kursoppdatering(data)["selskaper"][0]
    assert r["verdi"] == 20.0 and r["kjopskurs"] == 16.0      # bare splitten etter gjennomgangen teller
    assert abs(r["avstand"] - (15 / 16 - 1)) < 1e-9
    r2 = screener.kursoppdatering(data)["selskaper"][0]      # neste kveld: ikke juster to ganger
    assert r2["kjopskurs"] == 16.0 and len(r2["advarsler"]) == 1


def test_spinoff_fra_yahoo_er_ikke_splitt():
    import datetime as dt
    dei = lambda *xs: {"facts": {"dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [
        {"end": e, "val": v, "form": "10-Q", "filed": e} for e, v in xs]}}}}}
    flex = dei(("2023-10-20", 430e6), ("2024-01-26", 425e6))          # ingen hopp i aksjeantall
    assert sec_inputs.ekte_splitter(flex, [(dt.date(2024, 1, 1), 1.327)]) == []
    nvda = dei(("2024-05-17", 2.46e9), ("2024-08-23", 24.5e9))          # 10:1, antallet hopper
    assert sec_inputs.ekte_splitter(nvda, [(dt.date(2024, 6, 10), 10.0)]) == [(dt.date(2024, 6, 10), 10.0)]


def test_aksjer_rapportert_i_tusen_rettes():
    assert sec_inputs._skala_aksjer([1200.0, 1250.0, 1.2, 1.1, None]) == [1200.0, 1250.0, 1200.0, 1100.0, None]
    assert sec_inputs._skala_aksjer([500.0, 380.0, 520.0]) == [500.0, 380.0, 520.0]
    # under en tidel av det nyeste er fra før børsnoteringen, og året får ikke aksjetall
    assert sec_inputs._skala_aksjer([216.5, 222.2, 221.4, 200.6, 2.5]) == [216.5, 222.2, 221.4, 200.6, None]
    assert sec_inputs._skala_aksjer([300.0, 100.0, 40.0]) == [300.0, 100.0, 40.0]   # vanlig utvanning står


def test_ryddig_splittforhold():
    assert all(sec_inputs.ryddig_forhold(f) for f in (2, 3, 1.5, 1.25, 10, 20, 0.1, 0.5, 25))
    assert not sec_inputs.ryddig_forhold(1.327) and not sec_inputs.ryddig_forhold(0)


def test_tekster_personlige_ord():
    from aksjeverdi.tekster import personlige_ord
    assert personlige_ord("Min ærlige konklusjon er at du bør vente. Jeg fant ingenting.") == ["du", "jeg", "min", "ærlige"]
    assert personlige_ord("Beregningen viser at verdien med 20 % margin er 560. Søket fant ingen nyheter. Minimum 3 år.") == []


def test_tekster_skriver_om_ved_personlige_ord():
    from types import SimpleNamespace as NS
    from aksjeverdi import tekster
    svar = ["BESKRIVELSE:\nJeg tror selskapet er bra.\nMAKRO:\nMin konklusjon er at du bør vente.",
            "BESKRIVELSE:\nSelskapet lager maskiner.\nMAKRO:\nKonklusjonen er at marginen er liten."]
    kall = []

    class Klient:
        class beta:
            class messages:
                @staticmethod
                def create(messages, **kw):
                    kall.append([m["content"] for m in messages if m["role"] == "user"])
                    return NS(stop_reason="end_turn", content=[NS(type="text", text=svar[len(kall) - 1])])

    r = {"ticker": "CAT", "navn": "Caterpillar", "sektor": "Industri", "kurs": 571.1, "verdi": 699.6, "kjopskurs": 559.7}
    t = tekster.skriv(Klient, r)
    assert len(kall) == 2 and "personlige ord" in kall[1][-1]
    assert t["beskrivelse"] == "Selskapet lager maskiner." and not tekster.personlige_ord(t["makro"])


def test_sektor_og_bransje_paa_norsk():
    from aksjeverdi import screener
    data = {"selskaper": [{"ticker": "CAT", "sektor": "Industrials"}, {"ticker": "XYZ", "sektor": "Ukjent"}]}
    screener.fyll_bransje(data, [{"ticker": "CAT", "bransje": "Construction Machinery & Heavy Transportation Equipment"}])
    assert data["selskaper"][0] == {"ticker": "CAT", "sektor": "Industrials", "sektor_no": "Industri",
                                    "bransje": "Anleggsmaskiner og tunge kjøretøy"}
    assert data["selskaper"][1]["sektor_no"] == "Ukjent" and "bransje" not in data["selskaper"][1]


def test_syklisk_og_risikonivaa():
    from aksjeverdi import kvalitet as kv
    assert kv.syklisk("Energy", [5, 5, 5, 5, 5])
    assert kv.syklisk("Industrials", [5, 4, -1, 3, 3])            # ett år med negativ FCF
    assert kv.syklisk("Industrials", [5, 2, 4, 2, 4, 4, 4])        # to fall på over 25 % (4 -> 2 to ganger)
    assert not kv.syklisk("Industrials", [5, 4.5, 4.2, 4, 3.8, 3.5, 3.3])
    d = {"debt_y": [10], "cash_y": [50]}
    trygg = {"gjeld_fcf": -1, "roic": 0.30}
    assert kv.risikonivaa(trygg, d, False, [5] * 9)[:2] == (0.085, "svært trygg")
    assert kv.risikonivaa(trygg, d, False, [5] * 7)[0] == 0.09            # for kort historikk
    r = kv.risikonivaa({"gjeld_fcf": 2.5, "roic": 0.3}, {"debt_y": [100], "cash_y": [0]}, False, [5] * 9)
    assert r[:2] == (0.11, "gjeldstung") and r[2].startswith("netto gjeld er 2,5 års") and "over 2 år regnes som høyt" in r[2]
    assert kv.risikonivaa(trygg, d, True, [5] * 9)[:2] == (0.12, "syklisk")
    assert kv.risikonivaa({"gjeld_fcf": 2.5, "roic": 0.3}, {"debt_y": [100], "cash_y": [0]}, True, [5] * 9)[:2] == (0.12, "syklisk")   # syklisk går foran gjeld
    # høyere krav gir lavere verdi
    assert kv.verdi_med_vekst(10, 0.05, 0.085) > kv.verdi_med_vekst(10, 0.05) > kv.verdi_med_vekst(10, 0.05, 0.12)


def test_slaa_sammen_sec_numre():
    from aksjeverdi.sec_inputs import slaa_sammen
    a = {"entityName": "Ny", "facts": {"us-gaap": {"Revenues": {"units": {"USD": [{"end": "2026-06-30", "val": 2}]}}}}}
    b = {"entityName": "Gammel", "facts": {"us-gaap": {"Revenues": {"units": {"USD": [{"end": "2024-12-31", "val": 1}]}},
                                                         "Assets": {"units": {"USD": [{"end": "2024-12-31", "val": 9}]}}}}}
    c = slaa_sammen(a, b)
    assert c["entityName"] == "Ny" and len(c["facts"]["us-gaap"]["Revenues"]["units"]["USD"]) == 2
    assert "Assets" in c["facts"]["us-gaap"] and len(a["facts"]["us-gaap"]["Revenues"]["units"]["USD"]) == 1


PRE = b"""<linkbase xmlns="http://www.xbrl.org/2003/linkbase" xmlns:xlink="http://www.w3.org/1999/xlink">
<presentationLink xlink:role="http://x.com/role/ConsolidatedBalanceSheets">
<loc xlink:label="a" xlink:href="x.xsd#us-gaap_LiabilitiesAbstract"/>
<loc xlink:label="b" xlink:href="x.xsd#us-gaap_ShortTermBorrowings"/>
<loc xlink:label="c" xlink:href="x.xsd#us-gaap_LongTermDebtNoncurrent"/>
<loc xlink:label="d" xlink:href="x.xsd#us-gaap_LiabilitiesOtherThanLongtermDebtNoncurrent"/>
<loc xlink:label="e" xlink:href="x.xsd#us-gaap_NotesAndLoansReceivableNetNoncurrent"/>
<loc xlink:label="m1" xlink:href="x.xsd#x_MaskinerMember"/>
<loc xlink:label="m2" xlink:href="x.xsd#x_FinansMember"/>
<presentationArc xlink:from="a" xlink:to="b"/><presentationArc xlink:from="a" xlink:to="c"/>
<presentationArc xlink:from="a" xlink:to="d"/><presentationArc xlink:from="a" xlink:to="e"/>
<presentationArc xlink:from="c" xlink:to="m1"/><presentationArc xlink:from="c" xlink:to="m2"/>
</presentationLink></linkbase>"""
INST = b"""<xbrl xmlns="http://www.xbrl.org/2003/instance" xmlns:us-gaap="http://fasb.org/us-gaap/2025"
 xmlns:xbrldi="http://xbrl.org/2006/xbrldi">
<context id="c0"><entity><identifier>1</identifier></entity><period><instant>2025-12-31</instant></period></context>
<context id="c1"><entity><identifier>1</identifier><segment><xbrldi:explicitMember dimension="x:SegAxis">x:MaskinerMember</xbrldi:explicitMember></segment></entity><period><instant>2025-12-31</instant></period></context>
<context id="c2"><entity><identifier>1</identifier><segment><xbrldi:explicitMember dimension="x:SegAxis">x:FinansMember</xbrldi:explicitMember></segment></entity><period><instant>2025-12-31</instant></period></context>
<us-gaap:ShortTermBorrowings contextRef="c0">5000000</us-gaap:ShortTermBorrowings>
<us-gaap:LongTermDebtNoncurrent contextRef="c1">10000000</us-gaap:LongTermDebtNoncurrent>
<us-gaap:LongTermDebtNoncurrent contextRef="c2">20000000</us-gaap:LongTermDebtNoncurrent>
<us-gaap:LiabilitiesOtherThanLongtermDebtNoncurrent contextRef="c0">99000000</us-gaap:LiabilitiesOtherThanLongtermDebtNoncurrent>
<us-gaap:NotesAndLoansReceivableNetNoncurrent contextRef="c0">24000000</us-gaap:NotesAndLoansReceivableNetNoncurrent>
</xbrl>"""


def test_all_gjeld_fra_balansen_og_fradrag():
    from aksjeverdi import xbrl_gjeld as X
    g = X.balansegjeld(INST, PRE)
    f = X.finansfordringer(INST, PRE)
    # kortsiktig lån + langsiktig gjeld fordelt på to deler av konsernet; «annen gjeld» telles ikke
    assert g["2025-12-31"][0] == 35e6
    assert f["2025-12-31"][0] == 24e6
    d = {"ends": ["2025-12-31"], "debt_y": [30.0]}
    post = {"f": "2026-02-01", "g": {"2025-12-31": 35.0}, "r": {"2025-12-31": 24.0}}
    assert X.juster(d, [post], andel=0.5) == (35.0, 12.0)
    assert d["debt_y"] == [23.0]
    d = {"ends": ["2025-12-31"], "debt_y": [10.0]}   # fradraget gjør aldri gjelden negativ
    assert X.juster(d, [{"g": {}, "r": {"2025-12-31": 50.0}}], andel=1.0) == (10.0, 10.0) and d["debt_y"] == [0.0]


def _rad(t, **k):
    return {"ticker": t, "navn": t, "kvalitet": True, "kurs": 80.0, "verdi": 125.0, "kjopskurs": 100.0, "avstand": -0.2, **k}


def test_kursoppdatering_tar_alle_selskaper_og_merker_manglende_kurs(monkeypatch):
    from aksjeverdi import kurser
    monkeypatch.setattr(kurser, "kurser", lambda t, s=None: {x: 110.0 for x in t if x != "D"})
    data = {"screenet": "2026-12-19T06:00:00Z", "kurser_oppdatert": "2026-12-20T22:30:00Z",
            "selskaper": [_rad("A"), _rad("B", kvalitet=False, avstand=None), _rad("C"), _rad("D")]}
    a, b, _, d = screener.kursoppdatering(data)["selskaper"]
    assert a["kurs"] == 110.0 and abs(a["avstand"] - 0.1) < 1e-9
    assert b["kurs"] == 110.0 and b["avstand"] is None and abs(b["kurs_mot_verdi"] - 0.88) < 1e-9
    assert d["kurs"] == 80.0 and d["kurs_mangler_siden"] == "2026-12-20"


def test_kursoppdatering_stopper_naar_kildene_svikter(monkeypatch):
    import pytest
    from aksjeverdi import kurser
    monkeypatch.setattr(kurser, "kurser", lambda t, s=None: {})
    with pytest.raises(SystemExit):
        screener.kursoppdatering({"screenet": "2026-12-19", "selskaper": [_rad("A")]})


def test_teknisk_feil_beholder_forrige_tall(monkeypatch):
    from types import SimpleNamespace as NS
    from aksjeverdi.edgar import ManglerData
    import pytest

    def vurder(s, rabatt, lager=None, valutakurser=None):
        if s["ticker"] == "FEIL":
            raise OSError("nettverk")
        if s["ticker"] == "NY":
            raise ManglerData("for få år")
        return _rad(s["ticker"], antall_ok=6)
    sel = lambda *t: [{"ticker": x, "navn": x, "sektor": "Industrials"} for x in t]
    monkeypatch.setattr(screener, "vurder_selskap", vurder)
    monkeypatch.setattr(screener.time, "sleep", lambda s: None)
    monkeypatch.setattr(screener.universe, "sp500", lambda: sel("A", "B", "C", "D", "FEIL", "NY"))
    monkeypatch.setattr(screener.utland, "selskaper", lambda utelat=(): [])
    monkeypatch.setattr(screener.universe, "usa", lambda utelat=(): [])
    monkeypatch.setattr(screener.egne_regnskap, "selskaper", lambda: [])
    monkeypatch.setattr(screener.norge, "selskaper", lambda: [])
    monkeypatch.setattr(screener.indekser, "hent_tabeller", lambda: {})
    monkeypatch.setattr(screener.indekser, "medlemmer", lambda selskaper, sp500, *a, **k: {"S&P 500": {s["ticker"] for s in sp500}})
    a = NS(tickers=None, maks=None, rabatt=0.2)
    forrige = {"screenet": "2026-12-12T06:00:00Z", "selskaper": [_rad("FEIL", advarsler=["x"])]}
    ut = screener.full(a, forrige)
    f = next(r for r in ut["selskaper"] if r["ticker"] == "FEIL")
    assert f["regnskap_lest"] == "2026-12-12" and "2026-12-12" in f["advarsler"][-1] and len(f["advarsler"]) == 2
    assert [x["ticker"] for x in ut["hoppet_over"]] == ["NY"]
    igjen = screener.full(a, ut)     # feiler den neste uke også, beholdes den opprinnelige datoen og én advarsel
    f2 = next(r for r in igjen["selskaper"] if r["ticker"] == "FEIL")
    assert f2["regnskap_lest"] == "2026-12-12" and len(f2["advarsler"]) == 2
    monkeypatch.setattr(screener.universe, "sp500", lambda: sel("A", "FEIL"))
    with pytest.raises(SystemExit):
        screener.full(a, forrige)


def test_prosent_paa_norsk():
    from aksjeverdi.kvalitet import _p
    assert [_p(0.23), _p(0.037), _p(-0.037, True), _p(0.012, True), _p(None)] == ["23 %", "3,7 %", "−3,7 %", "+1,2 %", "–"]


def test_kontanter_uten_standardmerkelapp():
    post = lambda v: {"units": {"USD": [{"end": "2025-12-31", "val": v, "filed": "2026-02-01", "form": "10-K"}]}}
    reserve = "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"
    kontanter = lambda tags: sec_inputs.annual_and_ttm(sec_inputs.facts({"facts": {"us-gaap": tags}})["cash"], "inst")[0]
    assert kontanter({reserve: post(110)}) == 110
    assert kontanter({reserve: post(110), "CashAndCashEquivalentsAtCarryingValue": post(100)}) == 100   # standarden går foran


def test_driftsresultat_fra_nettoresultat_og_skatt():
    aar = lambda v: {"units": {"USD": [{"start": f"{y}-01-01", "end": f"{y}-12-31", "val": v, "filed": f"{y + 1}-02-01", "form": "10-K"}
                                       for y in range(2019, 2026)]}}
    cf = {"facts": {"us-gaap": {"NetCashProvidedByUsedInOperatingActivities": aar(9e6), "NetIncomeLoss": aar(6e6),
                                "IncomeTaxExpenseBenefit": aar(2e6)}}}
    assert sec_inputs.inputs(cf)["opinc_y"] == [8.0] * 7
    cf["facts"]["us-gaap"]["OperatingIncomeLoss"] = aar(7e6)
    assert sec_inputs.inputs(cf)["opinc_y"] == [7.0] * 7


def test_advarsel_ved_mulig_oppkjop():
    assert any("oppkjøp" in a for a in screener.advarsler({"sektor": "x"}, 0.1, 0.54))
    assert not screener.advarsler({"sektor": "x"}, 0.1, 0.12)


def test_vekst_over_lang_periode():
    from aksjeverdi import kvalitet as kv
    omnicom = [13.12, 7.56, 6.25, 3.70, 5.54, 7.30, 7.61, 6.40, 7.64, 7.08]
    g, aar = kv.vekst_lang(omnicom)
    assert aar == 10 and abs(g - 0.035) < 0.001
    assert kv.vekst_lang([4, 4, 4, 2, 2, 2, -1, -1, -1, -1])[1] == 7      # starter etter underskuddsårene
    assert kv.vekst_lang([4, 4, 4, 2, 2]) == (None, None)                  # for kort historikk
    assert kv.vekst_lang([-4, -4, -4, 2, 2, 2]) == (None, None)
    # tomme år behandles som i kort vekst: ett tomt år i en periode på 3 tåles, men det trengs 6 år med tall
    assert kv.vekst_lang([10.9, 9.1, 7.8, 6.6, 5.0, None, None, None, None, None]) == (None, None)
    assert kv.vekst_lang([4, 4, 4, 2, None, 2, 2])[1] == 7


def test_hopp_i_veksten_dempes():
    from aksjeverdi import kvalitet as kv
    assert abs(kv.historisk_vekst(0.12, 0.04, 0.10) - 0.08) < 1e-9       # middelverdien
    assert abs(kv.historisk_vekst(0.60, 0.05, 0.10) - 0.10) < 1e-9       # taket på 15 % før middelverdien
    assert kv.historisk_vekst(0.176, 0.035, 0.54) == 0.035                # hopp i omsetningen: bare den lange
    assert kv.historisk_vekst(0.04, 0.12, 0.54) == 0.04                   # avtakende vekst: den korte
    assert kv.historisk_vekst(0.50, 0.40, 0.90) == 0.15                   # varig sterk vekst beholdes
    assert kv.historisk_vekst(None, None, None) == 0
    assert kv.historisk_vekst(0.169, None, 0.078) == 0.10                  # lang mangler: bare den korte, tak 10 %
    assert kv.historisk_vekst(0.06, None, 0.078) == 0.06
    assert kv.historisk_vekst(0.20, None, 0.45) == 0.05                    # lang mangler og hopp i omsetningen: tak 5 %
    assert kv.historisk_vekst(-0.02, None, 0.01) == 0


def test_advarsel_ved_hopp_i_veksten():
    rad = {"sektor": "x", "vekst": 0.035, "vekst_lang": 0.035, "vekst_lang_aar": 10}
    a = screener.advarsler(rad, 0.176, 0.54)
    assert len(a) == 2 and "Beregnet verdi bruker 3,5 % vekst i året." in a[0] and "oppkjøp" in a[1]


def test_posisjon_gir_tre_trinn_for_evig_vekst():
    from aksjeverdi import kvalitet as kv

    def d(oms, margin, ek=40):
        n = len(oms)
        return {"rev_y": oms, "opinc_y": [o * m for o, m in zip(oms, margin)], "eq_y": [ek] * n, "debt_y": [0] * n, "cash_y": [0] * n}
    voksende = [100 * 1.06 ** -i for i in range(10)]
    pos, grunn = kv.posisjon(d(voksende, [0.2] * 10))
    assert pos == "sterk" and "10 av 10 år" in grunn
    assert kv.posisjon({**d(voksende, [0.2] * 10), "omsetning_ttm": 95, "omsetning_ttm_for": 100}) == ("vanlig", None)   # faller nå
    assert kv.posisjon(d(voksende, [0.2] * 10, ek=200)) == ("vanlig", None)          # for lav ROIC
    assert kv.posisjon(d(voksende, [0.185] * 3 + [0.2] * 7))[0] == "vanlig"          # marginen har falt 1,5 prosentpoeng
    assert kv.posisjon(d([100 * 1.03 ** -i for i in range(10)], [0.2] * 10))[0] == "vanlig"
    assert "omsetningen" in kv.posisjon(d([100] * 10, [0.2] * 10))[1]
    pos, grunn = kv.posisjon(d(voksende, [0.17] * 3 + [0.2] * 7))
    assert pos == "svak" and "3,0 prosentpoeng" in grunn
    assert kv.posisjon(d([100] * 5, [0.2] * 5)) == ("vanlig", None)                   # for kort historikk
    v = [kv.verdi_med_vekst(10, 0.05, 0.09, kv.G_EVIG_POSISJON[p]) for p in ("svak", "vanlig", "sterk")]
    assert v[0] < v[1] < v[2] and v[1] == kv.verdi_med_vekst(10, 0.05, 0.09)


def test_verdi_med_vekst_i_10_aar():
    from aksjeverdi import kvalitet as kv

    def gammel(base, g, r, evig):   # formelen før fanen «10 år» kom, med vekst i 5 år og nedtrapping i år 6-10
        v, cf = 0, base
        for t in range(1, 11):
            cf *= 1 + (g if t <= 5 else g - (g - evig) * (t - 5) / 5)
            v += cf / (1 + r) ** t
        return v + cf * (1 + evig) / (r - evig) / (1 + r) ** 10
    for g in (-0.08, 0, 0.03, 0.15):
        assert kv.verdi_med_vekst(10, g, 0.085, 0.032) == gammel(10, g, 0.085, 0.032)
    # Er veksten lik evig vekst, spiller perioden ingen rolle: verdien er base x (1 + g) / (r - g).
    assert abs(kv.verdi_med_vekst(10, 0.03, 0.09, 0.03, aar=10) - 10 * 1.03 / 0.06) < 1e-9
    # Høyere vekst enn evig vekst gir høyere verdi når den varer lenger, lavere vekst gir lavere verdi.
    assert kv.verdi_med_vekst(10, 0.15, 0.09, aar=10) > kv.verdi_med_vekst(10, 0.15, 0.09) * 1.3
    assert kv.verdi_med_vekst(10, 0.0, 0.09, aar=10) < kv.verdi_med_vekst(10, 0.0, 0.09)
    # Vekst i 10 år, så gradvis ned mot evig vekst (2 %) i år 11-15, og restverdien etter år 15.
    cf, v = 10, 0
    for t, g in enumerate([0.1] * 10 + [0.084, 0.068, 0.052, 0.036, 0.02], 1):
        cf *= 1 + g
        v += cf / 1.09 ** t
    v += cf * 1.02 / (0.09 - 0.02) / 1.09 ** 15
    assert abs(kv.verdi_med_vekst(10, 0.1, 0.09, 0.02, aar=10) - v) < 1e-9
    assert kv.verdi_med_vekst(-1, 0.1, 0.09, aar=10) is None


def test_listen_under_verdi_med_10_aars_vekst():
    # Kvalitetsaksje med 15 % vekst: verdien er 168,37 med 5 års vekst og 249,55 med 10 år, med margin 134,70 og 199,64.
    rad = {"ticker": "X", "kvalitet": True, "fcf_per_aksje": 5.0, "vekst": 0.15, "krav": 0.09, "evig_vekst": 0.03}
    rad["verdi"] = screener.kvalitet.verdi_med_vekst(5.0, 0.15, 0.09, 0.03)
    rad["kjopskurs"] = rad["verdi"] * 0.8
    lang = screener.verdi_lang(rad)
    assert abs(lang - screener.kvalitet.verdi_med_vekst(5.0, 0.15, 0.09, 0.03, aar=10)) < 1e-12 and lang > rad["verdi"] * 1.4
    assert screener.lister({**rad, "kurs": 100}) == {"alle", "liste", "kjop", "kjop10"}
    assert screener.lister({**rad, "kurs": 140}) == {"alle", "liste", "kjop10"}
    assert screener.lister({**rad, "kurs": 210}) == {"alle", "liste"}
    assert screener.lister({**rad, "kurs": 100, "verdi": None}) == {"alle", "liste"}   # ikke beregnet
    assert screener.lister({"ticker": "Y", "kurs": 70, "verdi": 100.0, "kjopskurs": 80.0}) == {"alle", "kjop"}   # eldre rad uten grunnlag

    # «Ny» i listen med 10 års vekst når kursen faller under verdien med margin der, men ikke med 5 år.
    forrige = {"selskaper": [{**rad, "kurs": 210}]}
    data = {"selskaper": [{**rad, "kurs": 140}]}
    screener.merk_nye(data, forrige, datetime.date(2026, 12, 29))
    assert data["selskaper"][0]["ny"] == {"kjop10": "2026-12-29"}


def test_varsler_bruker_verdi_med_margin_og_ikke_kjopskurs():
    from aksjeverdi import screener, tekster
    r = {"ticker": "X", "navn": "X", "sektor": "Industri", "kvalitet": True, "kurs": 70.0, "verdi": 100.0, "kjopskurs": 75.0,
         "avstand": -0.07, "regnskap": "2026-09-30"}
    data = {"krav": {"rabatt": 0.25}, "selskaper": [r]}
    for tekst in (screener.varsel(data, None), screener.maanedsplan(data)):
        assert "25 % margin" in tekst   # prosenten følger innstillingen
        assert "kjøpskurs" not in tekst.lower() and "kjøp under" not in tekst.lower()
    # Analysen skal ikke bygge på modellens beregnede verdi, men på hva kursen forutsetter og egne scenarier
    p = tekster.prompt({**r, "fcf_per_aksje": 5.0, "krav": 0.09, "evig_vekst": 0.03, "vekst": 0.05})
    assert "kjøpskurs" not in p.lower() and "100.00" not in p and "75.00" not in p
    assert "Dagens kurs 70,00 forutsetter" in p and "verdi i dag" in p


def test_grafer_i_egne_filer_for_alle_selskaper(tmp_path):
    import json
    data = {"selskaper": [_rad("NY", historikk={"aar": [2025]}), _rad("FEIL", kvalitet=False), _rad("UTEN")]}
    grafer = screener.skill_ut_grafer(data, {"NY": {"aar": [2024]}, "FEIL": {"aar": [2023]}, "BORTE": {"aar": [2020]}})
    assert grafer == {"NY": {"aar": [2025]}, "FEIL": {"aar": [2023]}}     # nye tall først, ellers de forrige
    assert all("historikk" not in r for r in data["selskaper"])
    screener.skriv_grafer(grafer, tmp_path)
    assert json.loads((tmp_path / "grafer.json").read_text()) == grafer
    assert json.loads((tmp_path / "grafer" / "NY.json").read_text()) == {"aar": [2025]}


def test_kurssjekk_uten_forrige_grafer_stopper(tmp_path, monkeypatch):
    import json, pytest
    (tmp_path / "data.json").write_text(json.dumps({"screenet": "2026-12-19T06:00:00Z", "selskaper": [_rad("A")]}))
    monkeypatch.setattr(screener, "kursoppdatering", lambda d: d)
    monkeypatch.setattr(screener, "fyll_bransje", lambda d, liste=None: None)
    kjor = lambda: screener.main(["kurser", "--forrige", str(tmp_path / "data.json"), "--ut", str(tmp_path / "ut"), "--ingen-telegram"])
    with pytest.raises(SystemExit):
        kjor()
    (tmp_path / "grafer.json").write_text(json.dumps({"A": {"aar": [2025]}}))
    kjor()
    assert (tmp_path / "ut" / "grafer" / "A.json").exists()


def test_netto_renter_snus_til_kostnad():
    post = lambda v: {"units": {"USD": [{"start": "2025-01-01", "end": "2025-12-31", "val": v, "filed": "2026-02-01", "form": "10-K"}]}}
    rente = lambda tags: sec_inputs.annual_and_ttm(sec_inputs.facts({"facts": {"us-gaap": tags}})["interest"], "flow")[0]
    assert rente({"InterestIncomeExpenseNonoperatingNet": post(-64)}) == 64
    assert rente({"InterestIncomeExpenseNonoperatingNet": post(-64), "InterestExpense": post(70)}) == 70


def test_ny_staar_en_uke_etter_at_selskapet_kom_inn():
    def rad(t, kurs, kvalitet=True, **mer):
        return {"ticker": t, "kurs": kurs, "verdi": 100.0, "kjopskurs": 80.0, "kvalitet": kvalitet, **mer}
    dag = lambda n: datetime.date(2026, 12, n)
    forrige = {"selskaper": [rad("INNE", 70), rad("FALT", 90), rad("BLIR_KVALITET", 90, False)]}
    data = {"selskaper": [rad("INNE", 70), rad("FALT", 79), rad("BLIR_KVALITET", 90), rad("HELT_NY", 90, False)]}
    screener.merk_nye(data, forrige, dag(1))
    ny = {r["ticker"]: r.get("ny") for r in data["selskaper"]}
    assert ny == {"INNE": None, "FALT": {"kjop": "2026-12-01"}, "BLIR_KVALITET": {"liste": "2026-12-01"}, "HELT_NY": {"alle": "2026-12-01"}}

    # Datoen beholdes når radene lages på nytt, og merket faller bort etter en uke.
    for n, ventet in ((7, {"kjop": "2026-12-01"}), (8, None)):
        neste = {"selskaper": [rad("FALT", 75)]}
        screener.merk_nye(neste, data, dag(n))
        assert neste["selskaper"][0].get("ny") == ventet

    # Selskapet går ut av listen, og første kjøring uten tidligere data merker ingen.
    ute = {"selskaper": [rad("FALT", 85)]}
    screener.merk_nye(ute, data, dag(2))
    assert "ny" not in ute["selskaper"][0]
    first = {"selskaper": [rad("FALT", 70)]}
    screener.merk_nye(first, None, dag(2))
    assert "ny" not in first["selskaper"][0]


def test_bremset_sier_hvilken_vekst_verdien_bruker_og_hvorfor():
    t = screener.bremset({"vekst": 0.075, "vekst_lang": -0.003, "vekst_lang_aar": 10}, 0.25, 0.11)
    assert t == ("Veksten har bremset: omsetningen økte 11 % siste 12 måneder, mens fri kontantstrøm per aksje har vokst "
                 "25 % i året de siste 3 årene. Beregnet verdi bruker 7,5 % vekst i året. "
                 "Den er lavere fordi veksten målt over 10 år var −0,3 % i året.")
    t = screener.bremset({"vekst": 0}, 0.083, -0.007)
    assert "omsetningen falt 0,7 %" in t and t.endswith("bruker 0 % vekst i året, fordi omsetningen falt.")
    assert screener.bremset({"vekst": 0.01}, 0.33, 0.01).endswith("1,0 % vekst i året, det samme som omsetningsveksten.")


def test_taket_i_varselet_er_10_prosent_naar_lang_vekst_mangler():
    t = screener.begrenset({"vekst_lang": None}, 0.169, 0.078)
    assert t.startswith("Historisk vekst 17 % i året er begrenset til 10 %, fordi veksten over lengre tid ikke kan måles.")
    assert screener.begrenset({"vekst_lang": 0.05}, 0.169, 0.078).startswith("Historisk vekst 17 % i året er begrenset til 15 %. ")
    assert screener.begrenset({"vekst_lang": 0.05}, 0.12, 0.078) == ""


def test_merk_indekser_gir_indeksene_og_landet_til_selskaper_i_s_og_p_500():
    sp = [{"ticker": "ACN", "cik": 1467373, "cik_alt": []}, {"ticker": "AAPL", "cik": 320193, "cik_alt": []},
          {"ticker": "LULU", "cik": 1397187, "cik_alt": []}]
    data = {"selskaper": [{"ticker": "ACN"}, {"ticker": "AAPL"}, {"ticker": "NVO", "land": "Danmark"}, {"ticker": "LULU"},
                          {"ticker": "UT", "sp500": True, "indekser": ["S&P 500"]}]}
    medlemmer = {"S&P 500": {"ACN", "AAPL", "LULU"}, "Nasdaq-100": {"AAPL"}, "Dow Jones": {"AAPL"}}
    screener.merk_indekser(data, sp, medlemmer, screener.utland.hjemland())
    acn, aapl, nvo, lulu, ut = data["selskaper"]
    assert data["indekser"] == ["S&P 500", "Nasdaq-100", "Dow Jones"]                 # rekkefølgen på nettsiden
    assert acn == {"ticker": "ACN", "indekser": ["S&P 500"], "land": "Irland"}       # Accenture står i europa.csv med Irland
    assert lulu["land"] == "Canada"                                                  # Lululemon står i kanada.csv
    assert aapl == {"ticker": "AAPL", "indekser": ["S&P 500", "Nasdaq-100", "Dow Jones"]}   # amerikanske får ikke land
    assert nvo == {"ticker": "NVO", "land": "Danmark"} and ut == {"ticker": "UT"}     # ute av indeksen, gamle merker fjernes


def test_kursmodus_beholder_indeksene_fra_lordagen(monkeypatch, tmp_path):
    forrige = {"screenet": "2026-12-19T06:00:00Z", "indekser": ["S&P 500"],
               "selskaper": [_rad("ACN", land="Irland", indekser=["S&P 500"], bransje="IT-tjenester"),
                             _rad("NVO", land="Danmark", bransje="Legemidler")]}
    (tmp_path / "forrige.json").write_text(json.dumps(forrige))
    monkeypatch.setattr(screener.kurser, "kurser", lambda tickere, splitter=None: {t: 90.0 for t in tickere})
    monkeypatch.setattr(screener, "skill_ut_grafer", lambda data, gamle: {"ACN": {}})
    hentet = []
    monkeypatch.setattr(screener.universe, "sp500", lambda: hentet.append(1) or [])
    screener.main(["kurser", "--forrige", str(tmp_path / "forrige.json"), "--ut", str(tmp_path / "ut"), "--ingen-telegram"])
    ut = json.loads((tmp_path / "ut" / "data.json").read_text())
    acn, nvo = ut["selskaper"]
    assert not hentet   # indeksene hentes bare i lørdagens gjennomgang
    assert ut["indekser"] == ["S&P 500"] and acn["indekser"] == ["S&P 500"] and acn["land"] == "Irland" and "indekser" not in nvo


def test_borsverdi_er_kurs_ganger_aksjer_i_dollar(monkeypatch):
    from aksjeverdi import utland
    monkeypatch.setattr(utland.kurser, "yahoo_chart", lambda t, *a, **k: (0.1,) if t == "NOKUSD=X" else (None,))
    rader = [_rad("A", aksjer=1e3), _rad("EQNR.OL", kursvaluta="NOK", kurs=250.0, aksjer=2e3), _rad("C")]
    screener.borsverdi(rader)
    assert rader[0]["borsverdi"] == 80e9
    assert abs(rader[1]["borsverdi"] - 50e9) < 1
    assert "borsverdi" not in rader[2]


def test_splitt_ganger_antall_aksjer(monkeypatch):
    import datetime
    from aksjeverdi import kurser
    def kurs(t, splitter=None):
        splitter["A"] = [(datetime.date(2026, 12, 22), 4.0)]
        return {"A": 25.0}
    monkeypatch.setattr(kurser, "kurser", kurs)
    data = {"screenet": "2026-12-19T06:00:00Z", "selskaper": [_rad("A", aksjer=1e3)]}
    r = screener.kursoppdatering(data)["selskaper"][0]
    assert r["aksjer"] == 4e3 and r["borsverdi"] == 100e9
