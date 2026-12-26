import io, json, zipfile
from datetime import date
import pytest
from aksjeverdi import bransjer, kurser, norge, screener, sec_inputs, utland

LEI = "5967007LIEEXZXTEST00"


def rapport(aar, valuta="EUR", uten=()):
    """En årsrapport i xBRL-JSON: tall for året og året før, slik ESEF krever."""
    f = {}

    def legg(navn, verdi, periode, enhet=f"iso4217:{valuta}", **dim):
        if navn not in uten:
            f[f"f{len(f)}"] = {"value": str(verdi), "decimals": -6, "dimensions": {
                "concept": navn if ":" in navn else "ifrs-full:" + navn, "entity": "scheme:" + LEI, "period": periode, "unit": enhet, **dim}}
    for y in (aar, aar - 1):
        v = 1.1 ** (y - 2020)   # alt vokser 10 % i året
        ar, slutt = f"{y}-01-01T00:00:00/{y + 1}-01-01T00:00:00", f"{y + 1}-01-01T00:00:00"
        legg("Revenue", 1000e6 * v, ar)
        legg("Revenue", 400e6 * v, ar, **{"ifrs-full:SegmentsAxis": "x:EnDel"})
        legg("ProfitLossFromOperatingActivities", 200e6 * v, ar)
        legg("IncomeTaxExpenseContinuingOperations", 140e6 * v, ar)
        legg("ProfitLossAttributableToOwnersOfParent", 150e6 * v, ar)
        legg("DilutedEarningsLossPerShare", 1.5 * v, ar, f"iso4217:{valuta}/xbrli:shares")
        legg("CashFlowsFromUsedInOperatingActivities", 220e6 * v, ar)
        legg("PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities", 40e6 * v, ar)
        legg("PaymentsOfLeaseLiabilitiesClassifiedAsFinancingActivities", 10e6 * v, ar)
        legg("InterestPaidClassifiedAsFinancingActivities", 5e6 * v, ar)
        legg("EquityAttributableToOwnersOfParent", 600e6 * v, slutt)
        legg("CashAndCashEquivalents", 100e6 * v, slutt)
        legg("LongtermBorrowings", 50e6 * v, slutt)
        legg("selskap:PurchaseOfShips", 7e6, ar)
    f["tekst"] = {"value": "Selskapet AS", "dimensions": {"concept": "ifrs-full:NameOfReportingEntityOrOtherMeansOfIdentification", "entity": LEI,
                                                         "period": f"{aar}-01-01T00:00:00/{aar + 1}-01-01T00:00:00", "language": "no"}}
    return {"documentInfo": {}, "facts": f}


def lagret(valuta="EUR", aar=range(2021, 2026), uten=()):
    return {"navn": "Selskapet ASA", "lei": LEI, "rapporter": [
        {"periode": f"{y}-12-31", "innsendt": f"{y + 1}-04-01", "url": f"/{y}.json", "tall": norge.les_rapport(rapport(y, valuta, uten))} for y in aar]}


def selskap(**k):
    return {"ticker": "TEST.OL", "navn": "Selskapet ASA", "sektor": "Industrials", "bransje": "Conglomerates", "cik": None, "cik_alt": [], "land": "NO",
            "skjema": norge.SKJEMA, "aksjer_per_adr": 1.0, "adr_dato": "2000-01-01", "norsk": lagret(**k)}


def inputs(l, splitter=(), kurs=None):
    til = utland.tilpass(norge.fakta(l), 1.0, "2000-01-01", list(splitter), kurs or {}, til="NOK")
    return sec_inputs.inputs(*til[:2])


def test_listen():
    rader = norge.liste()
    tickere = [r["ticker"] for r in rader]
    assert len(set(tickere)) == len(tickere) and all(t.endswith(".OL") for t in tickere)
    assert all(r["sektor"] in bransjer.SEKTOR and r["bransje"] in bransjer.BRANSJE and r["sektor"] not in screener.FINANS for r in rader)
    med = {norge._navn(s["navn"]) for s in utland.europa()}   # Equinor og Frontline kommer fra SEC
    assert not med & {norge._navn(r["navn"]) for r in rader}


def test_rapport_leses_uten_segmenter_og_med_riktig_dato():
    tall = norge.les_rapport(rapport(2021))
    oms = [p for p in tall if p[0] == "Revenue"]
    assert [(p[1:4], round(p[4] / 1e6)) for p in oms] == [(("EUR", "2020-01-01", "2020-12-31"), 1000), (("EUR", "2021-01-01", "2021-12-31"), 1100)]
    assert ("EUR", "", "2021-12-31") in [p[1:4] for p in tall if p[0] == "CashAndCashEquivalents"]
    assert {p[1] for p in tall if p[0] == "DilutedEarningsLossPerShare"} == {"EUR/shares"}
    assert [x[0] for x in norge.egne_linjer(rapport(2021))] == ["selskap:PurchaseOfShips"] * 2


def test_fem_rapporter_gir_seks_aar_i_kroner():
    d = inputs(lagret(), kurs={"EURNOK": 11.0})
    assert d["years"] == [2025, 2024, 2023, 2022, 2021, 2020] and norge.mangler(d) is None
    assert abs(d["cfo"][-1] - (220 - 10 - 5) * 11) < 1e-6 and abs(d["shares"][-1] - 100) < 1e-6
    assert norge.mangler(inputs(lagret(aar=range(2022, 2026)), kurs={"EURNOK": 11.0})) == "trenger minst 6 hele år med regnskap, har 5"


def test_splitt_mellom_rapportene():
    l = lagret("NOK")
    d = inputs(l, [(date(2026, 6, 1), 5.0)])
    assert all(abs(x - 500) < 1e-6 for x in d["shares"])


def test_mangler_investeringer_gir_ingen_verdi(monkeypatch):
    monkeypatch.setattr(kurser, "yahoo_chart", lambda *a, **k: (100.0, [], []))
    s = selskap(valuta="NOK", uten=("PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",))
    with pytest.raises(screener.edgar.ManglerData, match="mangler investeringer"):
        screener.vurder_selskap(s, 0.2, {})


def test_verdi_i_kroner_foelger_valutakursen(monkeypatch):
    monkeypatch.setattr(kurser, "yahoo_chart", lambda t, *a, **k: (11.0, []) if t == "EURNOK=X" else (300.0, [], []))
    monkeypatch.setattr(screener.edgar, "hent_fakta", lambda cik: 1 / 0)
    r = screener.vurder_selskap(selskap(), 0.2, {}, {})
    assert (r["valuta"], r["kursvaluta"], r["valutakurs"], r["land"]) == ("EUR", "NOK", 11.0, "Norge")
    assert r["kvalitet"] and abs(r["fcf_per_aksje_siste"] / 11 - 1.65 * (1.1 ** 5 * 2 + 1.1 ** 4) / 3) < 1e-6
    for_ = r["verdi"]
    monkeypatch.setattr(kurser, "yahoo_chart", lambda t, *a, **k: {"EURNOK=X": (12.1, [])}[t])
    screener.ny_valutakurs([r])
    assert abs(r["verdi"] / for_ - 1.1) < 1e-9


def test_henting_velger_beste_rapport_og_bruker_ikke_epost(monkeypatch):
    monkeypatch.setenv("SEC_USER_AGENT", "Navn navn@example.com")
    hentet = []

    def innsending(aar, url, feil=0, lagt_inn=None):
        return {"type": "filing", "id": url, "attributes": {"period_end": f"{aar}-12-31", "json_url": url, "error_count": feil,
                "date_added": lagt_inn or f"{aar + 1}-03-20 10:00:00"}, "relationships": {"entity": {"data": {"type": "entity", "id": "1"}}}}

    def svar(url, hoder=None, **k):
        assert "@" not in hoder["User-Agent"]
        hentet.append(url)
        if "/api/filings" in url:
            return json.dumps({"data": [innsending(2024, "/a.json", 3), innsending(2024, "/2024.json"), innsending(2024, None),
                                        innsending(2025, "/2025.json", lagt_inn="2026-11-01")],
                               "included": [{"type": "entity", "id": "1", "attributes": {"name": "SELSKAPET ASA", "identifier": LEI}}]})
        return json.dumps(rapport(int(url[-9:-5])))
    monkeypatch.setattr(norge, "hent", svar)
    monkeypatch.setattr(norge.time, "sleep", lambda s: None)
    treff = norge.register()[norge._navn("Selskapet ASA")]
    l, _ = norge.hent_selskap({"navn": "Selskapet ASA"}, treff)
    assert [(r["periode"], r["innsendt"]) for r in l["rapporter"]] == [("2024-12-31", "2025-03-20"), ("2025-12-31", "2026-04-30")]
    n = len(hentet)
    norge.hent_selskap({"navn": "Selskapet ASA"}, treff, l)   # ingenting nytt å laste ned
    assert len(hentet) == n


def test_avvik_fra_yahoo():
    cf = norge.fakta(lagret("NOK"))
    d = inputs(lagret("NOK"))
    v = 1.1 ** 5
    assert norge.avvik(cf, d, {"cfo": {2025: 220 * v}, "eq_y": {2025: 600 * v}, "capex": {2025: -40 * v}}) == []
    assert norge.avvik(cf, d, {"cfo": {2025: 300 * v}, "ni_y": {2019: 5}}) == ["OperatingCashFlow 2025: 354 her, 483 hos Yahoo"]


def test_skattekostnaden_brukes_i_roic_paa_norsk_sokkel(monkeypatch):
    monkeypatch.setattr(kurser, "yahoo_chart", lambda *a, **k: (300.0, [], []))
    uten = "IncomeTaxExpenseContinuingOperations"
    vanlig, sokkel, mangler = (screener.vurder_selskap({**selskap(valuta="NOK", uten=u), "ticker": t}, 0.2, {})
                               for t, u in (("TEST.OL", ()), ("AKRBP.OL", ()), ("AKRBP.OL", (uten,))))
    # driftsresultat 200 og skatt 140 i rapporten: 30 % igjen, mot 79 % med vanlig sats og 22 % når skatten mangler
    for r, igjen in ((sokkel, 0.30), (mangler, 0.22)):
        assert abs(r["roic"] / vanlig["roic"] - igjen / 0.79) < 1e-9 and r["verdi"] == vanlig["verdi"]
        assert abs(r["historikk"]["roic"][-1] / vanlig["historikk"]["roic"][-1] - igjen / 0.79) < 1e-3
    assert "skattekostnaden" in sokkel["merknad"] and "skattekostnaden" not in vanlig["merknad"]
    assert utland.NORSK_SOKKEL <= {s["ticker"] for s in utland.europa()} | {r["ticker"] for r in norge.liste()}


IXBRL = """<html xmlns="http://www.w3.org/1999/xhtml" xmlns:ix="http://www.xbrl.org/2013/inlineXBRL" xmlns:xbrli="http://www.xbrl.org/2003/instance"
 xmlns:xbrldi="http://xbrl.org/2006/xbrldi" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><body><ix:header><ix:resources>
<xbrli:context id="a"><xbrli:entity><xbrli:identifier scheme="x">LEI</xbrli:identifier></xbrli:entity><xbrli:period><xbrli:startDate>2025-01-01</xbrli:startDate><xbrli:endDate>2025-12-31</xbrli:endDate></xbrli:period></xbrli:context>
<xbrli:context id="b"><xbrli:entity><xbrli:identifier scheme="x">LEI</xbrli:identifier></xbrli:entity><xbrli:period><xbrli:instant>2025-12-31</xbrli:instant></xbrli:period></xbrli:context>
<xbrli:context id="c"><xbrli:entity><xbrli:identifier scheme="x">LEI</xbrli:identifier></xbrli:entity><xbrli:period><xbrli:instant>2025-12-31</xbrli:instant></xbrli:period>
<xbrli:scenario><xbrldi:explicitMember dimension="ifrs-full:ComponentsOfEquityAxis">x:Y</xbrldi:explicitMember></xbrli:scenario></xbrli:context>
<xbrli:unit id="nok"><xbrli:measure>iso4217:NOK</xbrli:measure></xbrli:unit>
<xbrli:unit id="ps"><xbrli:divide><xbrli:unitNumerator><xbrli:measure>iso4217:NOK</xbrli:measure></xbrli:unitNumerator><xbrli:unitDenominator><xbrli:measure>xbrli:shares</xbrli:measure></xbrli:unitDenominator></xbrli:divide></xbrli:unit>
</ix:resources></ix:header>
<ix:nonFraction name="ifrs-full:Revenue" contextRef="a" unitRef="nok" scale="6" format="ixt:num-dot-decimal"><span>31</span>\u00a0562</ix:nonFraction>
<ix:nonFraction name="ifrs-full:DilutedEarningsLossPerShare" contextRef="a" unitRef="ps" sign="-" format="ixt:num-comma-decimal">1.009,04</ix:nonFraction>
<ix:nonFraction name="ifrs-full:Equity" contextRef="b" unitRef="nok" scale="3" format="ixt:fixed-zero">-</ix:nonFraction>
<ix:nonFraction name="ifrs-full:Equity" contextRef="c" unitRef="nok" scale="3">5</ix:nonFraction>
<ix:nonFraction name="ifrs-full:Borrowings" contextRef="b" unitRef="nok" xsi:nil="true"></ix:nonFraction>
<ix:nonFraction name="eget:LeaseInterestPaid" contextRef="a" unitRef="nok" scale="6">196</ix:nonFraction>
<ix:nonFraction name="eget:InterestPaidExLeaseInterestPaid" contextRef="a" unitRef="nok" scale="6">192</ix:nonFraction>
<ix:nonFraction name="eget:InterestPaidOperatingActivities" contextRef="a" unitRef="nok" scale="6">50</ix:nonFraction>
<ix:nonFraction name="ifrs-full:PurchaseOfIntangibleAssetsClassifiedAsInvestingActivities" contextRef="a" unitRef="nok" scale="6">10</ix:nonFraction>
<ix:nonFraction name="ifrs-full:PaymentsForDevelopmentProjectExpenditure" contextRef="a" unitRef="nok" scale="6">22</ix:nonFraction>
</body></html>"""


def test_leser_esef_pakken_direkte():
    fil = io.BytesIO()
    with zipfile.ZipFile(fil, "w") as z:
        z.writestr("selskap/reports/selskap-2025.xhtml", IXBRL)
        z.writestr("selskap/META-INF/reports.xml", "<x/>")
    aar = ("2025-01-01", "2025-12-31")
    assert norge.les_rapport(norge.fra_ixbrl(fil)) == sorted([
        ("Revenue", "NOK", *aar, 31562e6), ("DilutedEarningsLossPerShare", "NOK/shares", *aar, -1009.04), ("Equity", "NOK", "", "2025-12-31", 0.0),
        ("InterestPaidClassifiedAsFinancingActivities", "NOK", *aar, 388e6),
        ("PurchaseOfIntangibleAssetsClassifiedAsInvestingActivities", "NOK", *aar, 32e6)])


def test_avviklet_virksomhet_gir_advarsel(monkeypatch):
    monkeypatch.setattr(kurser, "yahoo_chart", lambda *a, **k: (300.0, [], []))
    s = selskap(valuta="NOK")
    assert not any("skilt ut" in a for a in screener.vurder_selskap(s, 0.2, {})["advarsler"])
    s["norsk"]["rapporter"][-1]["tall"].append(["DilutedEarningsLossPerShareFromDiscontinuedOperations", "NOK/shares", "2025-01-01", "2025-12-31", 1.0])
    assert any("41 % av resultatet" in a for a in screener.vurder_selskap(s, 0.2, {})["advarsler"])
