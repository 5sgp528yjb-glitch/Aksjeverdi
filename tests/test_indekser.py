import datetime
import re
import pytest
from aksjeverdi import indekser

# Slik Wikipedia bygger tabellene: endringer med to rader overskrift, og selskapene med fotnoter og navnet som overskrift i hver rad
SIDE = """<html><body>
<table class="wikitable"><tr><th rowspan="2">Date</th><th colspan="2">Added</th></tr><tr><th>Ticker</th><th>Security</th></tr>
<tr><td>2026-12-22</td><td>SSNC</td><td>SS&amp;C</td></tr></table>
<table class="wikitable sortable" id="constituents"><tbody>
<tr><th>Company</th><th>Exchange</th><th>Symbol</th><th>Industry</th></tr>
<tr><th scope="row"><a href="/wiki/3M">3M</a></th><td>NYSE</td><td><a href="x">MMM</a><sup class="reference">[1]</sup></td><td>Conglomerate</td></tr>
<tr><th scope="row">Berkshire Hathaway</th><td>NYSE</td><td>BRK.B</td><td>Insurance</td></tr>
<tr><th scope="row">Apple Inc.</th><td>NASDAQ</td><td>NASDAQ: AAPL</td><td>Technology</td></tr>
</tbody></table></body></html>"""


def test_tabellen_med_selskapene_velges_og_fotnoter_tas_ikke_med():
    # navnet står i en th-celle i hver rad, og «NASDAQ: AAPL» blir AAPL
    assert indekser.tabell(SIDE, 3, 3) == [("MMM", "3M", "", ""), ("BRK.B", "Berkshire Hathaway", "", ""), ("AAPL", "Apple Inc.", "", "")]
    with pytest.raises(ValueError, match=re.escape("constituents: Company|Exchange|Symbol|Industry, 3 rader, 3 tickere")):
        indekser.tabell(SIDE, 30, 30)   # et urimelig antall selskaper brukes ikke, og feilen sier hva som ble funnet


def test_celler_over_flere_rader_flytter_ikke_kolonnene():
    side = """<table class="wikitable"><tr><th>Company</th><th>Exchange</th><th>Symbol</th></tr>
    <tr><td>3M</td><td rowspan="2">NYSE</td><td>MMM</td></tr><tr><td>Amgen</td><td>AMGN</td></tr>
    <tr><td colspan="2">Apple Inc. (NASDAQ)</td><td>AAPL</td></tr></table>"""
    assert [x[:2] for x in indekser.tabell(side, 3, 3)] == [("MMM", "3M"), ("AMGN", "Amgen"), ("AAPL", "Apple Inc. (NASDAQ)")]


def test_s_og_p_400_gir_gics_sektor_og_bransje():
    side = """<table class="wikitable" id="constituents"><tr><th>Symbol</th><th>Security</th><th>GICS Sector</th><th>GICS Sub-Industry</th></tr>
    <tr><td>WEX</td><td>WEX Inc.</td><td>Financials</td><td>Transaction &amp; Payment Processing Services</td></tr>
    <tr><td>MOG.A</td><td>Moog</td><td>Industrials</td><td>Aerospace &amp; Defense</td></tr></table>"""
    tabeller = {"S&P 400": indekser.tabell(side, 2, 2)}
    selskaper = [{"ticker": "WEX", "sektor": "Information Technology", "bransje": "Software – Infrastructure"},
                 {"ticker": "MOG-A", "sektor": "Industrials", "bransje": "Aerospace & Defense"}, {"ticker": "ANNET", "sektor": "Energy", "bransje": "Uranium"}]
    indekser.gics(selskaper, tabeller)
    assert [(s["sektor"], s["bransje"]) for s in selskaper] == [("Financials", "Transaction & Payment Processing Services"),
                                                               ("Industrials", "Aerospace & Defense"), ("Energy", "Uranium")]
    indekser.gics(selskaper, {"S&P 400": None})   # feilet hentingen, står Yahoos inndeling


def test_tabell_uten_vanlig_klasse_brukes_naar_den_har_tickere():
    side = """<table class="infobox"><tr><th>Nasdaq-100</th></tr><tr><td>Constituents</td><td>3</td></tr></table>
    <table class="sortable"><tr><th>Ticker</th><th>Company</th></tr><tr><td>ADBE</td><td>Adobe</td></tr>
    <tr><td>AMD</td><td>AMD</td></tr><tr><td>ABNB</td><td>Airbnb</td></tr></table>"""
    assert [x[0] for x in indekser.tabell(side, 3, 3)] == ["ADBE", "AMD", "ABNB"]
    with pytest.raises(ValueError, match=re.escape("blant 2 tabeller (- (sortable): Ticker|Company, 3 rader, 3 tickere)")):
        indekser.tabell(side, 30, 30)   # faktaboksen er ikke med i feilmeldingen


def test_flyttet_tabell_hentes_fra_listesiden_det_lenkes_til(monkeypatch, capsys):
    artikkel = """<p>Main article: <a href="./List_of_largest_daily_changes_in_the_Dow_Jones_Industrial_Average">daily</a>
    <a href="./List_of_stock_exchanges">børser</a> <a href="/wiki/List_of_Dow_Jones_Industrial_Average_companies">selskapene</a></p>
    <table class="wikitable"><tr><th>Year</th><th>Closing value</th></tr><tr><td>2025</td><td>48063</td></tr></table>"""
    hentet = []
    def hent(url, *a, **k):
        hentet.append(url.rsplit("/", 1)[-1])
        if url.endswith("List_of_Dow_Jones_Industrial_Average_companies"):
            return SIDE.encode()
        if url.endswith("Dow_Jones_Industrial_Average"):
            return artikkel.encode()
        raise OSError("404")
    monkeypatch.setattr(indekser, "hent", hent)
    monkeypatch.setattr(indekser, "WIKI", {"Dow Jones": (("Dow_Jones_Industrial_Average",), 3, 3)})
    assert [x[0] for x in indekser.hent_tabeller()["Dow Jones"]] == ["MMM", "BRK.B", "AAPL"]
    assert hentet == ["Dow_Jones_Industrial_Average", "List_of_Dow_Jones_Industrial_Average_companies"]   # selskapene først
    assert "tabellen står nå på https://en.wikipedia.org/wiki/List_of_Dow_Jones_Industrial_Average_companies" in capsys.readouterr().err
    # finnes tabellen ingen steder, sier feilen hva som ble prøvd, og indeksen tas fra forrige gjennomgang
    monkeypatch.setattr(indekser, "hent", lambda url, *a, **k: artikkel.encode() if url.endswith("Average") else (_ for _ in ()).throw(OSError("404")))
    assert indekser.hent_tabeller() == {"Dow Jones": None}
    logg = capsys.readouterr().err
    assert "Fikk ikke Dow Jones fra Wikipedia (Dow_Jones_Industrial_Average: fant ingen tabell" in logg
    assert "List_of_Dow_Jones_Industrial_Average_companies: 404; List_of_largest_daily_changes" in logg and "stock_exchanges" not in logg


def test_lenker_til_sider_om_selskapene_i_indeksen():
    side = """<a href="./Nasdaq-100_components">a</a> <a href="/wiki/List_of_Nasdaq_100_companies#x">b</a>
    <a href="./Nasdaq-100">c</a> <a href="./Historical_components_of_the_Nasdaq-100">d</a> <a href="./Category:Nasdaq-100_companies">e</a>
    <a href="./List_of_S%26P_400_companies">f</a> <a rel="mw:WikiLink" href="https://en.wikipedia.org/wiki/List_of_Nasdaq-100_milestones">g</a>"""
    assert indekser.listelenker(side, "Nasdaq-100") == ["Nasdaq-100_components", "List_of_Nasdaq_100_companies", "List_of_Nasdaq-100_milestones"]


def test_tsx_finnes_paa_tickeren_i_usa_eller_navnet_og_ikke_hos_amerikanske_med_samme_ticker():
    selskaper = [{"ticker": t, "navn": n} for t, n in [("T", "AT&T Inc."), ("TU", "TELUS Corporation"), ("SAP", "SAP SE"),
                                                        ("CNQ", "Canadian Natural Resources Limited"), ("WCN", "Waste Connections, Inc."),
                                                        ("BRK.B", "Berkshire Hathaway")]]
    liste = [("T", "Telus"), ("SAP", "Saputo"), ("CNQ", "Canadian Natural Resources"), ("WCN", "Waste Connections"), ("L", "Loblaw")]
    funnet, mangler = indekser.finn(indekser.TSX, liste, selskaper, kanadiske={"TU", "CNQ"})
    assert funnet == {"TU", "CNQ", "WCN"} and mangler == ["SAP", "L"]
    funnet, mangler = indekser.finn("Dow Jones", [("BRK-B", ""), ("MMM", "")], selskaper, set())
    assert funnet == {"BRK.B"} and mangler == ["MMM"]


def test_feiler_wikipedia_brukes_forrige_gjennomgang(monkeypatch, capsys):
    def hent(url, *a, **k):
        if "Nasdaq" in url:
            raise OSError("nettverk")
        return SIDE.encode()
    monkeypatch.setattr(indekser, "hent", hent)
    monkeypatch.setattr(indekser, "WIKI", {"Nasdaq-100": (("Nasdaq-100",), 1, 5), "Dow Jones": (("Dow",), 3, 3)})
    selskaper = [{"ticker": t, "navn": t} for t in ("MMM", "AAPL", "EQNR", "TEL.OL")]
    forrige = {"selskaper": [{"ticker": "AAPL", "indekser": ["S&P 500", "Nasdaq-100"]}, {"ticker": "MMM", "indekser": ["S&P 500"]}]}
    ut = indekser.medlemmer(selskaper, [{"ticker": "AAPL"}, {"ticker": "MMM"}], forrige=forrige, i_dag=datetime.date(2026, 12, 29))
    assert list(ut) == ["S&P 500", "Nasdaq-100", "Dow Jones", "OBX"]   # rekkefølgen på nettsiden, S&P 400 og TSX 60 uten selskaper
    assert ut["Nasdaq-100"] == {"AAPL"} and ut["Dow Jones"] == {"MMM", "AAPL"} and {"EQNR", "TEL.OL"} <= ut["OBX"]
    logg = capsys.readouterr().err
    assert "Fikk ikke Nasdaq-100 fra Wikipedia (Nasdaq-100: nettverk)" in logg and "Nasdaq-100: bruker 1 selskaper fra forrige gjennomgang" in logg
    assert "Dow Jones: 3 selskaper på Wikipedia, 2 i screeneren. Ikke med: BRK.B" in logg
    assert "OBX har trolig endret seg" not in logg
    indekser.medlemmer(selskaper, [], tabeller={}, i_dag=datetime.date(2027, 3, 22))
    assert "Oppdater OBX_LISTE" in capsys.readouterr().err   # påminnelse når neste revisjon har trådt i kraft


def test_obx_listen_finnes_i_screeneren():
    from aksjeverdi import norge, utland
    tickere = {r["ticker"] for r in norge.liste()} | {s["ticker"] for s in utland.selskaper()}
    utenfor = indekser.OBX_LISTE - tickere   # banker, forsikring og holdingselskaper er ikke med, og BW LPG har hovedkontor i Singapore
    assert utenfor == {"AKER.OL", "BNOR.OL", "BWLP", "DNB.OL", "GJF.OL", "STB.OL"}
    assert len(indekser.OBX_LISTE) == 25
