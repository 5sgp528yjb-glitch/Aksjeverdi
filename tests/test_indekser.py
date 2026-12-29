import datetime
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
    assert indekser.tabell(SIDE, 3, 3) == [("MMM", "3M"), ("BRK.B", "Berkshire Hathaway"), ("AAPL", "Apple Inc.")]
    with pytest.raises(ValueError):
        indekser.tabell(SIDE, 30, 30)   # et urimelig antall selskaper brukes ikke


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
    monkeypatch.setattr(indekser, "WIKI", {"Nasdaq-100": ("Nasdaq-100", 1, 5), "Dow Jones": ("Dow", 3, 3)})
    selskaper = [{"ticker": t, "navn": t} for t in ("MMM", "AAPL", "EQNR", "TEL.OL")]
    forrige = {"selskaper": [{"ticker": "AAPL", "indekser": ["S&P 500", "Nasdaq-100"]}, {"ticker": "MMM", "indekser": ["S&P 500"]}]}
    ut = indekser.medlemmer(selskaper, [{"ticker": "AAPL"}, {"ticker": "MMM"}], forrige=forrige, i_dag=datetime.date(2026, 12, 29))
    assert list(ut) == ["S&P 500", "Nasdaq-100", "Dow Jones", "OBX"]   # rekkefølgen på nettsiden, S&P 400 og TSX 60 uten selskaper
    assert ut["Nasdaq-100"] == {"AAPL"} and ut["Dow Jones"] == {"MMM", "AAPL"} and {"EQNR", "TEL.OL"} <= ut["OBX"]
    logg = capsys.readouterr().err
    assert "Fikk ikke Nasdaq-100 fra Wikipedia" in logg and "Dow Jones: 3 selskaper på Wikipedia, 2 i screeneren. Ikke med: BRK.B" in logg
    assert "OBX har trolig endret seg" not in logg
    indekser.medlemmer(selskaper, [], i_dag=datetime.date(2027, 3, 22))
    assert "Oppdater OBX_LISTE" in capsys.readouterr().err   # påminnelse når neste revisjon har trådt i kraft


def test_obx_listen_finnes_i_screeneren():
    from aksjeverdi import norge, utland
    tickere = {r["ticker"] for r in norge.liste()} | {s["ticker"] for s in utland.selskaper()}
    utenfor = indekser.OBX_LISTE - tickere   # banker, forsikring og holdingselskaper er ikke med, og BW LPG har hovedkontor i Singapore
    assert utenfor == {"AKER.OL", "BNOR.OL", "BWLP", "DNB.OL", "GJF.OL", "STB.OL"}
    assert len(indekser.OBX_LISTE) == 25
