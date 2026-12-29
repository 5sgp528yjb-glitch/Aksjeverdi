import io, json, zipfile
from collections import defaultdict
from datetime import date
import pytest
from aksjeverdi import bransjer, esef, kurser, norge, screener, sec_inputs, utland

CAPEX = "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities"
SOLGT = "CashFlowsFromUsedInOperatingActivitiesDiscontinuedOperations"
BALANSE = {"CashAndCashEquivalents", "Equity", "EquityAttributableToOwnersOfParent", "LongtermBorrowings", "LeaseLiabilities", "EquityAndLiabilities"}
# Ett år i millioner. Alt vokser 10 % i året fra 2020
GRUNN = {"Revenue": 1000, "ProfitLossFromOperatingActivities": 200, "IncomeTaxExpenseContinuingOperations": 140, "ProfitLossAttributableToOwnersOfParent": 150,
         "DepreciationAndAmortisationExpense": 30, "CashGeneratedFromUsedInOperations": 220, CAPEX: 40, "PaymentsOfLeaseLiabilitiesClassifiedAsFinancingActivities": 10,
         "InterestPaidClassifiedAsFinancingActivities": 5, "DividendsPaidClassifiedAsFinancingActivities": 60, "CashAndCashEquivalents": 100, "Equity": 620,
         "EquityAttributableToOwnersOfParent": 600, "LongtermBorrowings": 50, "LeaseLiabilities": 30}
SUMMER = {norge.OPERATIV: {"CashGeneratedFromUsedInOperations": 1, SOLGT: 1}, norge.INVESTERING: {CAPEX: -1, "PaymentsToAcquireThings": -1},
          norge.FINANSIERING: {"PaymentsOfLeaseLiabilitiesClassifiedAsFinancingActivities": -1, "InterestPaidClassifiedAsFinancingActivities": -1,
                               "DividendsPaidClassifiedAsFinancingActivities": -1},
          "EquityAndLiabilities": {"Equity": 1, "LongtermBorrowings": 1, "LeaseLiabilities": 1}}
NS = " ".join(f'xmlns{p}="{u}"' for p, u in {
    "": "http://www.w3.org/1999/xhtml", ":ix": "http://www.xbrl.org/2013/inlineXBRL", ":xbrli": "http://www.xbrl.org/2003/instance", ":l": "http://www.w3.org/1999/xlink",
    ":link": "http://www.xbrl.org/2003/linkbase", ":xbrldi": "http://xbrl.org/2006/xbrldi", ":xsi": "http://www.w3.org/2001/XMLSchema-instance"}.items())


def kontekst(id_, periode, del_=""):
    return (f'<xbrli:context id="{id_}"><xbrli:entity><xbrli:identifier scheme="x">LEI</xbrli:identifier></xbrli:entity><xbrli:period>{periode}</xbrli:period>'
            + (f'<xbrli:scenario><xbrldi:explicitMember dimension="ifrs-full:ComponentsOfEquityAxis">{del_}</xbrldi:explicitMember></xbrli:scenario>' if del_ else "")
            + "</xbrli:context>")


def zip_(filer):
    fil = io.BytesIO()
    with zipfile.ZipFile(fil, "w") as z:
        for navn, innhold in filer.items():
            z.writestr(navn, innhold)
    fil.seek(0)
    return fil


def pakke(aar, valuta="EUR", uten=(), endret=None):
    """En ESEF-pakke med tall for året og året før. `endret` er millioner som legges til eller byttes ut, `uten` er linjer som ikke er merket."""
    deler, minoritet = [f'<xbrli:unit id="v"><xbrli:measure>iso4217:{valuta}</xbrli:measure></xbrli:unit><xbrli:unit id="a"><xbrli:measure>xbrli:shares</xbrli:measure></xbrli:unit>'], "DividendsPaid" + esef.MINORITET
    for y in (aar, aar - 1):
        t = {k: round(x * 1.1 ** (y - 2020) * 1e6) for k, x in {**GRUNN, **(endret or {})}.items()}
        for sum_, linjer in SUMMER.items():
            t[sum_] = sum(vekt * t.get(k, 0) for k, vekt in linjer.items())
        t["IncreaseDecreaseInCashAndCashEquivalents"] = t[norge.OPERATIV] + t[norge.INVESTERING] + t[norge.FINANSIERING]
        periode = f"<xbrli:startDate>{y}-01-01</xbrli:startDate><xbrli:endDate>{y}-12-31</xbrli:endDate>"
        deler += [kontekst(f"p{y}", periode), kontekst(f"d{y}", f"<xbrli:instant>{y}-12-31</xbrli:instant>"),
                  kontekst(f"m{y}", periode, "ifrs-full:NoncontrollingInterestsMember"),
                  f'<ix:nonFraction name="ifrs-full:AdjustedWeightedAverageShares" contextRef="p{y}" unitRef="a" decimals="0">100000000</ix:nonFraction>']
        deler += [f'<ix:nonFraction name="ifrs-full:{k.replace(esef.MINORITET, "")}" contextRef="{"m" if k == minoritet else "d" if k in BALANSE else "p"}{y}" unitRef="v" '
                  f'decimals="0"{" sign=" + chr(34) + "-" + chr(34) if x < 0 else ""}>{abs(x):,}</ix:nonFraction>' for k, x in t.items() if k not in uten]
    lenker = "".join(
        '<link:calculationLink>' + "".join(f'<link:loc l:href="ifrs.xsd#ifrs-full_{k}" l:label="{k}"/>' for k in (sum_, *linjer))
        + "".join(f'<link:calculationArc l:from="{sum_}" l:to="{k}" weight="{vekt}"/>' for k, vekt in linjer.items()) + "</link:calculationLink>" for sum_, linjer in SUMMER.items())
    return zip_({"s/reports/s.xhtml": f"<html {NS}><body>{''.join(deler)}</body></html>", "s/s_cal.xml": f"<link:linkbase {NS}>{lenker}</link:linkbase>"})


def rapporter(aar=range(2021, 2026), **k):
    return [(esef.les(pakke(y, **k)), f"{y + 1}-04-01", str(y)) for y in aar]


def selskap(**k):
    return {"ticker": "TEST.OL", "navn": "Selskapet ASA", "sektor": "Industrials", "bransje": "Conglomerates", "cik": None, "cik_alt": [], "land": "NO", "utelatt": "",
            "advarsel": "", "skjema": norge.SKJEMA, "aksjer_per_adr": 1.0, "adr_dato": "2000-01-01", "newsweb": "1", "norsk": norge.tall_fra(rapporter(**k))[0]}


def inputs(s, splitter=(), kurs=None):
    return sec_inputs.inputs(*utland.tilpass(norge.fakta(s), 1.0, "2000-01-01", list(splitter), kurs or {}, til="NOK")[:2])


# --- Filene som ligger i repoet ---

def test_listen():
    rader = norge.liste()
    tickere = [r["ticker"] for r in rader]
    assert len(set(tickere)) == len(tickere) and all(t.endswith(".OL") for t in tickere)
    assert all(r["sektor"] in bransjer.SEKTOR and r["bransje"] in bransjer.BRANSJE and r["sektor"] not in screener.FINANS for r in rader)
    med = {s["navn"].casefold() for s in utland.selskaper()}   # Equinor og Frontline kommer fra SEC
    assert not med & {r["navn"].casefold() for r in rader} and all(r["newsweb"].isdigit() for r in rader)
    assert set(norge.UTLAND) <= set(tickere) and set(norge.UTLAND.values()) <= set(utland.LAND)
    assert not any(r["utelatt"] and r["advarsel"] for r in rader) and all(r["advarsel"].endswith(".") for r in rader if r["advarsel"])


def test_lagrede_tall_er_hele():
    med = {r["ticker"]: r for r in norge.liste() if not r["utelatt"]}
    tall = norge.les()
    assert set(tall) == set(med) and norge.glemte_noter() == []
    for t, rader in tall.items():
        aar = sorted(int(slutt[:4]) for slutt in rader)
        assert norge.mangler(rader) is None and aar == list(range(aar[0], aar[-1] + 1)), t
        for slutt, r in rader.items():
            assert r["levert"] > slutt and r["aksjer"] > 1 and r["omsetning"] > 0 and r["investeringer"] >= 0, (t, slutt)
            assert all((r[f] or 0) >= 0 for f in ("leie", "minoritet", "gjeld", "utbytte", "opsjoner", "avskrivninger", "rente")), (t, slutt)
        siste = rader[max(rader)]   # solgt virksomhet i resultatet må forklares på aksjesiden
        assert abs(siste["avviklet"] or 0) <= 0.1 * abs(siste["nettoresultat"]) or med[t]["advarsel"], t


def test_noter_har_kilde_og_hoerer_til_et_aar():
    raa, sett = norge.les(noter=False), defaultdict(set)
    for n in norge._csv(norge.NOTER):
        assert n["kilde"] and float(n["verdi"]) == float(n["verdi"]) and n["felt"] in [*norge.FELT, "snittkurs", "sluttkurs"], n
        assert n["år"] in {slutt[:4] for slutt in raa[n["ticker"]]} and n["år"] not in sett[(n["ticker"], n["felt"])], n
        sett[(n["ticker"], n["felt"])].add(n["år"])


# --- Lesing av årsrapporten ---

def test_leser_esef_pakken():
    aar, dag = "<xbrli:startDate>2025-01-01</xbrli:startDate><xbrli:endDate>2026-01-01T00:00:00</xbrli:endDate>", "<xbrli:instant>2025-12-31</xbrli:instant>"
    tall = lambda navn, k, tekst, mer="", enhet="n": f'<ix:nonFraction name="{navn}" contextRef="{k}" unitRef="{enhet}" {mer}>{tekst}</ix:nonFraction>'
    html = f"<html {NS}><body>" + kontekst("a", aar) + kontekst("b", dag) + kontekst("c", dag, "x:EnDel") + kontekst("m", aar, "ifrs-full:NoncontrollingInterestsMember") + (
        '<xbrli:unit id="n"><xbrli:measure>iso4217:NOK</xbrli:measure></xbrli:unit>'
        '<xbrli:unit id="p"><xbrli:divide><xbrli:unitNumerator><xbrli:measure>iso4217:NOK</xbrli:measure></xbrli:unitNumerator>'
        '<xbrli:unitDenominator><xbrli:measure>xbrli:shares</xbrli:measure></xbrli:unitDenominator></xbrli:divide></xbrli:unit>') + "".join([
            tall("ifrs-full:Revenue", "a", "<span>31</span>\u00a0562", 'scale="6" decimals="-6" format="ixt:num-dot-decimal"'),
            tall("ifrs-full:Revenue", "a", "31 562,4", 'scale="6" decimals="-5" format="ixt4:num-comma-decimal"'),   # det mest nøyaktige vinner
            tall("ifrs-full:Revenue", "a", "31,6", 'scale="9" decimals="-8" format="ixt:numcommadecimal"'),
            tall("ifrs-full:DilutedEarningsLossPerShare", "a", "1.009,04", 'sign="-" decimals="2" format="ixt:num-comma-decimal"', "p"),
            tall("ifrs-full:Equity", "b", "-", 'scale="3" format="ixt:fixed-zero"'), tall("ifrs-full:Equity", "c", "5", 'scale="3" decimals="3"'),
            tall("ifrs-full:DividendsPaid", "m", "7", 'scale="6" decimals="-6"'), tall("ifrs-full:Borrowings", "b", "", 'xsi:nil="true"'),
            tall("eget:Tekst", "b", "ikke et tall")]) + "</body></html>"
    # Pakken ligger i en ny zip ved siden av en forhåndsvisning
    r = esef.les(zip_({"forhandsvisning.html": "<p>ikke xhtml", "inni.zip": zip_({"s/reports/s.xhtml": html}).getvalue()}))
    p = ("2025-01-01", "2025-12-31")
    assert r.tall == {("Revenue", *p): 31562.4e6, ("DilutedEarningsLossPerShare", *p): -1009.04, ("Equity", "", p[1]): 0.0, ("DividendsPaid/minoritet", *p): 7e6}
    assert r.enhet[("Revenue", *p)] == "NOK" and r.enhet[("DilutedEarningsLossPerShare", *p)] == "NOK/shares"


def test_linjer_foelger_summene():
    def linjer(**tall):
        return esef.Rapport([(k, "", "d", v * 1e6, "NOK", 0) for k, v in tall.items()], [("Sum", {"A": 1, "Del": -1}), ("Del", {"B": 1, "C": 1})]).linjer("Sum", "", "d")
    assert linjer(Sum=60, A=100, Del=40, B=30, C=10) == ({"A": 100e6, "B": -30e6, "C": -10e6}, 0)   # delsummen deles opp
    assert linjer(Sum=60, A=100, Del=40, B=30) == ({"A": 100e6, "Del": -40e6}, 0)   # ikke når linjene under den mangler
    assert linjer(Sum=60, A=100, Del=-40) == ({"A": 100e6, "Del": -40e6}, 0)   # merket med feil fortegn
    assert linjer(Sum=60, A=101, Del=40)[1] == 0 and linjer(Sum=60, A=110, Del=40)[1] == -10e6   # avrunding er greit, men ikke avvik
    assert linjer(A=1) == (None, None)


# --- Fra rapport til tall ---

def test_fem_rapporter_gir_seks_aar_i_kroner():
    s = selskap()
    assert norge.tall_fra(rapporter())[1] == [] and norge.mangler(s["norsk"]) is None
    r = s["norsk"]["2020-12-31"]
    assert (r["drift"], r["investeringer"], r["leie"], r["rente_finans"], r["utbytte"], r["gjeld"], r["egenkapital"]) == (220, 40, 10, 5, 60, 50, 600)
    d = inputs(s, kurs={"EURNOK": 11.0})
    assert d["years"] == [2025, 2024, 2023, 2022, 2021, 2020]
    assert abs(d["cfo"][-1] - (220 - 10 - 5) * 11) < 1e-6 and abs(d["shares"][-1] - 100) < 1e-6
    assert norge.mangler(selskap(aar=range(2022, 2026))["norsk"]) == "trenger minst 6 hele år med regnskap, har 5"


def test_solgt_virksomhet_og_minoritetseiere_trekkes_fra():
    r = selskap(endret={SOLGT: 30, "DividendsPaid" + esef.MINORITET: 20})["norsk"]["2020-12-31"]
    assert (r["drift"], r["minoritet"], r["utbytte"]) == (220, 20, 40)   # driften er 250 med den solgte delen, og alt utbytte er 60


def test_det_som_ikke_stemmer_skrives_ut():
    tall, sjekk = norge.tall_fra(rapporter([2021], endret={"PaymentsToAcquireThings": 90}))
    assert [x for x in sjekk if x.startswith("2021")] == ["2021 ukjent investering: PaymentsToAcquireThings -99.0"] and tall["2021-12-31"]["investeringer"] == 44
    tall, sjekk = norge.tall_fra(rapporter([2021], uten=[CAPEX]))
    assert "2020 investering: ingen linjer" in sjekk and tall["2020-12-31"]["investeringer"] is None
    tall, sjekk = norge.tall_fra(rapporter([2021], uten=["DividendsPaidClassifiedAsFinancingActivities"]))
    assert "2020 finansiering: linjene avviker med -60.0 fra summen" in sjekk
    tall, sjekk = norge.tall_fra(rapporter([2021], uten=["LongtermBorrowings"]))
    assert "2020 balansen: linjene avviker med 50.0" in sjekk
    assert "2020 solgt virksomhet ga 30. Se om den er med i kontantstrømmen" in norge.tall_fra(rapporter([2021], endret={"ProfitLossFromDiscontinuedOperations": 30}))[1]


def test_nyeste_rapport_brukes_naar_den_er_hel():
    ny = (esef.les(pakke(2022, endret={CAPEX: 50})), "2023-04-01", "ny")
    assert norge.tall_fra([*rapporter([2021]), ny])[0]["2021-12-31"]["investeringer"] == 55
    ny = (esef.les(pakke(2022, endret={CAPEX: 50}, uten=[CAPEX])), "2023-04-01", "ny")
    assert norge.tall_fra([*rapporter([2021]), ny])[0]["2021-12-31"]["investeringer"] == 44


def test_aksjetall_fra_resultat_per_aksje():
    r = lambda per: esef.Rapport([("ProfitLossAttributableToOwnersOfParent", "a", "b", 150e6, "NOK", 0), ("DilutedEarningsLossPerShare", "a", "b", per, "NOK/shares", 2)])
    assert norge.resultat(r(1.5), "a", "b")[0]["aksjer"] == 100e6 and norge.resultat(r(1.5), "a", "b")[1] == []
    assert norge.resultat(r(0.15), "a", "b")[1] == ["antall aksjer er usikkert: 1000.0 fra 0.15 per aksje"]


@pytest.fixture
def filer(monkeypatch, tmp_path):
    for navn in ("LISTE", "TALL", "NOTER"):
        monkeypatch.setattr(norge, navn, str(tmp_path / navn))
    (tmp_path / "LISTE").write_text("ticker;navn;sektor;bransje;newsweb;utelatt;advarsel\nT.OL;Selskapet ASA;Industrials;Conglomerates;1;;\nUTE.OL;Ute ASA;Energy;;2;en grunn;\n")

    def noter(*rader):
        (tmp_path / "NOTER").write_text("\n".join(["ticker;år;felt;verdi;kilde", *(f"T.OL;{x};note" for x in rader)]), encoding="utf-8")
    return noter


def test_noter_gaar_foran_og_valutabytte_regnes_om(filer):
    norge.skriv({"T.OL": norge.tall_fra([*rapporter(range(2021, 2024), valuta="NOK"), *rapporter([2025])])[0]})
    filer("2025;gjeld;12.5", "2024;leie;1")
    tall = norge.les()["T.OL"]
    assert sorted(tall) == ["2024-12-31", "2025-12-31"] and tall["2025-12-31"]["gjeld"] == 12.5 and tall["2024-12-31"]["leie"] == 1   # kroneårene kan ikke brukes
    assert norge.glemte_noter() == ["T.OL: leie for 2025 må hentes fra notene i årsrapporten"]
    filer(*(f"{y};{k}" for y in range(2020, 2024) for k in ("snittkurs;10", "sluttkurs;8")))
    r = norge.les()["T.OL"]["2020-12-31"]
    assert (r["valuta"], r["drift"], r["egenkapital"], r["aksjer"]) == ("EUR", 22, 75, 100)
    assert [(s["ticker"], s["utelatt"], bool(s["norsk"])) for s in norge.selskaper()] == [("T.OL", "", True), ("UTE.OL", "en grunn", False)]


# --- Modellen ---

def test_splitt_mellom_rapportene():
    assert all(abs(x - 500) < 1e-6 for x in inputs(selskap(valuta="NOK"), [(date(2026, 6, 1), 5.0)])["shares"])
    d = inputs(selskap(valuta="NOK"), [(date(2024, 6, 1), 5.0)])   # årene fra 2023 er fra rapporter levert etter splitten
    assert [round(x) for x in d["shares"][1:]] == [100, 100, 500, 500, 500, 500] or [round(x) for x in d["shares"][1:]] == [100, 100, 100, 500, 500, 500]


def test_skip_erstattes_minst_like_fort_som_de_avskrives():
    s = {**selskap(valuta="NOK", endret={"DepreciationAndAmortisationExpense": 90}), "bransje": "Marine Shipping"}
    assert abs(inputs(s)["capex"][-1] - 80) < 1e-6   # 90 minus 10 i leie, som allerede er trukket fra kontantstrømmen


def test_utelatte_og_uferdige_tall_gir_ingen_verdi(monkeypatch):
    monkeypatch.setattr(kurser, "yahoo_chart", lambda *a, **k: 1 / 0)
    for s, grunn in (({**selskap(), "utelatt": "ble delt opp i 2026"}, "ble delt opp i 2026"), (selskap(uten=[CAPEX]), "mangler investeringer for 2025, 2024"),
                     (selskap(aar=[2025]), "trenger minst 6 hele år med regnskap, har 2")):
        with pytest.raises(screener.edgar.ManglerData, match=grunn):
            screener.vurder_selskap(s, 0.2, {})


def test_verdi_i_kroner_foelger_valutakursen(monkeypatch):
    monkeypatch.setattr(kurser, "yahoo_chart", lambda t, *a, **k: (11.0, []) if t == "EURNOK=X" else (300.0, [], []))
    monkeypatch.setattr(screener.edgar, "hent_fakta", lambda cik: 1 / 0)
    r = screener.vurder_selskap({**selskap(), "advarsel": "Vannkraften ble solgt."}, 0.2, {}, {})
    assert (r["valuta"], r["kursvaluta"], r["valutakurs"], r["land"]) == ("EUR", "NOK", 11.0, "Norge")
    assert r["kvalitet"] and abs(r["fcf_per_aksje_siste"] / 11 - 1.65 * (1.1 ** 5 * 2 + 1.1 ** 4) / 3) < 1e-6
    assert "Vannkraften ble solgt." in r["advarsler"] and r["rapporter_url"].endswith("issuer=1")
    for_ = r["verdi"]
    monkeypatch.setattr(kurser, "yahoo_chart", lambda t, *a, **k: {"EURNOK=X": (12.1, [])}[t])
    screener.ny_valutakurs([r])
    assert abs(r["verdi"] / for_ - 1.1) < 1e-9


def test_skattekostnaden_brukes_i_roic_paa_norsk_sokkel(monkeypatch):
    monkeypatch.setattr(kurser, "yahoo_chart", lambda *a, **k: (300.0, [], []))
    uten = ["IncomeTaxExpenseContinuingOperations"]
    vanlig, sokkel, mangler = (screener.vurder_selskap({**selskap(valuta="NOK", uten=u), "ticker": t}, 0.2, {})
                               for t, u in (("TEST.OL", []), ("AKRBP.OL", []), ("AKRBP.OL", uten)))
    # driftsresultat 200 og skatt 140 i rapporten: 30 % igjen, mot 79 % med vanlig sats og 22 % når skatten mangler
    for r, igjen in ((sokkel, 0.30), (mangler, 0.22)):
        assert abs(r["roic"] / vanlig["roic"] - igjen / 0.79) < 1e-9 and r["verdi"] == vanlig["verdi"]
        assert abs(r["historikk"]["roic"][-1] / vanlig["historikk"]["roic"][-1] - igjen / 0.79) < 1e-3
    assert "skattekostnaden" in sokkel["merknad"] and "skattekostnaden" not in vanlig["merknad"]
    assert utland.NORSK_SOKKEL <= {s["ticker"] for s in utland.selskaper()} | {r["ticker"] for r in norge.liste()}


# --- Henting ---

def test_oppdatering_leser_bare_nye_rapporter_og_sender_ikke_epost(filer, monkeypatch, capsys):
    monkeypatch.setenv("SEC_USER_AGENT", "Navn navn@example.com")
    aar, lastet = [2021, 2022, 2023, 2024], []

    def svar(url, hoder=None, **k):
        assert "@" not in hoder["User-Agent"] and "issuer=2" not in url
        if "yahoo" in url:
            return json.dumps({"timeseries": {"result": [{"meta": {"type": ["annualCapitalExpenditure"]}, "annualCapitalExpenditure": [
                None, {"asOfDate": "2024-12-31", "reportedValue": {"raw": -58.5e6}}, {"asOfDate": "2023-12-31", "reportedValue": {"raw": -99e6}}]}]}})
        if "/list?" in url:   # en norsk og en engelsk melding med samme fil, og en uten vedlegg
            return json.dumps({"data": {"messages": [{"messageId": f"{y}{i}", "publishedTime": f"{y + 1}-04-01T07:00:00.000Z", "numbAttachments": n}
                                                     for y in aar for i, n in ((1, 2), (2, 2), (3, 0))]}})
        nr = url.split("essageId=")[1].split("&")[0]
        if "/message?" in url:
            return json.dumps({"data": {"message": {"attachments": [{"id": 1, "name": "Rapport.PDF"}, {"id": 2, "name": f"S-{nr[:4]}.ZIP"}]}}})
        lastet.append(int(nr[:4]))
        return pakke(int(nr[:4]), valuta="NOK", endret={"Revenue": 900} if nr[:4] == "2025" else None).getvalue()   # omsetningen føres på en ny måte fra 2025
    monkeypatch.setattr(norge, "hent", svar)
    norge.main([])
    assert lastet == [2021, 2022, 2023, 2024] and "T.OL: trenger minst 6 hele år med regnskap, har 5\n    investeringer 2023: 53.2 her, -99.0 hos Yahoo" in capsys.readouterr().out
    aar.append(2025)
    norge.main(["--tickers", "t.ol"])
    ut = capsys.readouterr().out
    assert lastet[4:] == [2025] and "T.OL: klar" in ut and "2024 omsetningen er endret fra 1464 til 1318. Eldre år må få en note" in ut
    rader = norge.les()["T.OL"]
    assert sorted(rader) == [f"{y}-12-31" for y in range(2020, 2026)] and rader["2024-12-31"]["levert"] == "2026-04-01" and rader["2020-12-31"]["drift"] == 220
    monkeypatch.setattr(norge, "hent", lambda *a, **k: 1 / 0)   # en feil endrer ikke tallene som ligger der
    norge.main([])
    assert norge.les()["T.OL"] == rader and "feilet" in capsys.readouterr().out


def test_meldinger_om_nye_aksjer_og_fusjoner(filer, monkeypatch, capsys):
    perioder = []

    def svar(url, hoder=None, **k):
        assert "@" not in hoder["User-Agent"] and "issuer=2" not in url   # utelatte selskaper hoppes over
        if "yahoo" in url:
            return json.dumps({"timeseries": {"result": [{"meta": {"type": ["quarterlyOrdinarySharesNumber"]}, "quarterlyOrdinarySharesNumber": [
                None, {"asOfDate": "2026-09-30", "reportedValue": {"raw": 110e6}}, {"asOfDate": "2026-06-30", "reportedValue": {"raw": 100e6}}]}]}})
        if "/list?" in url:
            perioder.append(url.split("fromDate=")[1])
            return json.dumps({"data": {"messages": [
                {"messageId": 1, "publishedTime": "2026-11-02T07:00:00.000Z", "title": "Selskapet ASA:  Private placement\nsuccessfully completed"},
                {"messageId": 2, "publishedTime": "2026-11-03T07:00:00.000Z", "title": "Mandatory notification of trade - primary insider buys shares"},
                {"messageId": 3, "publishedTime": "2026-11-04T07:00:00.000Z", "title": "Selskapet ASA: Third quarter 2026 results"}]}})
        return json.dumps({"data": {"message": {"publishedTime": "2026-11-02T07:00:00.000Z", "title": "Private placement",
                                                "body": "<p>Selskapet har solgt 10&nbsp;000\n nye aksjer.</p>"}}})
    monkeypatch.setattr(norge, "hent", svar)
    monkeypatch.setattr(norge, "les", lambda: {"T.OL": {"2024-12-31": {"aksjer": 90.0}, "2025-12-31": {"aksjer": 100.0}}})
    assert norge.hendelser(1, "2026-06-01", "2026-12-26") == [("2026-11-02", "1", "Selskapet ASA: Private placement successfully completed")]
    assert perioder == ["2026-06-01&toDate=2026-08-30", "2026-08-31&toDate=2026-11-29", "2026-11-30&toDate=2026-12-26"]
    norge.main(["--meldinger", "2026-12-01"])
    assert capsys.readouterr().out == ("T.OL Selskapet ASA: 1 meldinger, Yahoo har 110.0 mill. aksjer per 2026-09-30, +10.0 % mot utvannet snitt for 2025 som modellen bruker\n"
                                       "    2026-11-02 https://newsweb.oslobors.no/message/1 Selskapet ASA: Private placement successfully completed\n")
    norge.main(["--melding", "1"])
    assert capsys.readouterr().out == "2026-11-02 Private placement\nSelskapet har solgt 10 000 nye aksjer.\n"
