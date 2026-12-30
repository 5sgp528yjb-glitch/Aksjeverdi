import json
from datetime import date

from aksjeverdi import makro, tekster

GOD = ("BESKRIVELSE:\nSelskapet lager maskiner.\n"
       "KORT:\nOmsetningen steg 5 %, og fri kontantstrøm økte 8 %. Dagens kurs forutsetter et fall på rundt 5 % i året, "
       "mens det mest sannsynlige er vekst på rundt 3 %, så aksjen ser billig ut.\n"
       "MAKRO:\nSiste kvartal: Omsetningen steg 5 %.\n\n"
       "Bransje og økonomi: Renter betyr lite.\n\n"
       "Hvorfor kursen er lav: Markedet frykter lavere marginer.\n\n"
       "For: Lav gjeld.\n\n"
       "Imot: Hard konkurranse.\n\n"
       "Fri kontantstrøm nå: Fri kontantstrøm per aksje er pengene som blir igjen til eierne. Modellen bruker 2,00.\n\n"
       "Fri kontantstrøm framover: Mest sannsynlig vokser fri kontantstrøm per aksje med rundt 3 % i året, og aksjen er da verdt rundt 30.\n\n"
       "Konklusjon: Dagens kurs forutsetter et fall på rundt 5 % i året. Samlet ser aksjen billig ut.")


def _data():
    rad = lambda t, k, kv=True: {"ticker": t, "navn": t, "kvalitet": kv, "kurs_mot_verdi": k, "kurs": 10.0}
    return {"selskaper": [rad("DYR", 1.4), rad("BILLIG", 0.4), rad("MIDT", 0.8), rad("SVAK", 0.3, kv=False),
                          {"ticker": "UTEN", "navn": "UTEN", "kvalitet": True, "kurs_mot_verdi": None}]}


def test_kvalitetsaksjer_billigst_forst():
    assert [r["ticker"] for r in makro.kvalitetsaksjer(_data())] == ["BILLIG", "MIDT", "DYR"]


def test_skal_skrives_mangler_eller_gammel(tmp_path, monkeypatch):
    monkeypatch.setattr(tekster, "MAPPE", str(tmp_path))
    (tmp_path / "BILLIG.json").write_text(json.dumps({"oppdatert": "28.12.2026"}))
    (tmp_path / "DYR.json").write_text(json.dumps({"oppdatert": "01.12.2026"}))
    valgt = makro.skal_skrives(_data(), maks_alder=20, idag=date(2026, 12, 30))
    assert [r["ticker"] for r in valgt] == ["MIDT", "DYR"]   # BILLIG er 2 dager gammel, DYR 29 dager


def test_kontroller_godtar_riktig_oppsett():
    assert makro.kontroller(*tekster.deler(GOD)) == []


def test_kontroller_finner_feil():
    feil = makro.kontroller("Jeg tror selskapet er bra.", "", "Kjøpskurs 50.\n\n- punkt")
    assert any("personlige ord" in f for f in feil)
    assert any("kjøpskurs" in f for f in feil)
    assert any("avsnitt" in f for f in feil)
    assert any("punktliste" in f for f in feil)
    assert "kortversjonen mangler" in feil


def test_kontroller_krever_etiketter_kontantstrom_og_hva_kursen_forutsetter():
    b, k, m = tekster.deler(GOD)
    avsnitt = m.split("\n\n")
    feil = makro.kontroller(b, k, "\n\n".join(avsnitt[:5] + ["Fri kontantstrøm nå: Driften gikk bra.", avsnitt[6],
                                                            "Konklusjon: Aksjen ser billig ut."]))
    assert any("forutsetter" in f for f in feil) and any("fri kontantstrøm per aksje" in f for f in feil)
    feil = makro.kontroller(b, k, m.replace("Hvorfor kursen er lav: ", ""))
    assert feil == ["avsnitt 3 skal begynne med «Hvorfor kursen er lav:»"]
    feil = makro.kontroller(b, k, m.replace("Samlet ser", "Kursen er 40 % under beregnet verdi. Samlet ser"))
    assert feil == ["nevner modellens beregnede verdi eller verdien med margin"]


def test_kortversjonen_er_kort_uten_belop():
    b, k, m = tekster.deler(GOD)
    assert makro.kontroller(b, k.replace("Omsetningen steg 5 %", "Omsetningen steg til 1,42 milliarder dollar"), m) == [
        "kortversjonen har beløp: 1,42 milliarder dollar"]
    assert makro.kontroller(b, k + " Kursen er 14,75 dollar.", m) == ["kortversjonen har beløp: 14,75 dollar"]
    assert any("ett avsnitt" in f for f in makro.kontroller(b, k + "\n\nMer.", m))
    assert any("høyst" in f for f in makro.kontroller(b, k + " ord" * 130, m))
    assert makro.kontroller(b, k.replace("omtrent", "").replace("Dagens kurs forutsetter", "Kursen viser"), m) == [
        "kortversjonen sier ikke hva dagens kurs forutsetter"]


def test_etikettene_er_like_paa_nettsiden():
    import pathlib
    side = (pathlib.Path(__file__).parent.parent / "site" / "aksje.html").read_text(encoding="utf-8")
    assert "const ETIKETTER = [" + ", ".join(f'"{e}"' for e in tekster.ETIKETTER) + "];" in side


def test_lagre_skriver_json(tmp_path, monkeypatch):
    monkeypatch.setattr(tekster, "MAPPE", str(tmp_path))
    monkeypatch.setattr(makro, "BUFFER", str(tmp_path / "buffer"))
    ut = makro.lagre({"ticker": "X", "kurs": 12.5}, GOD, "claude-opus-5-5", idag=date(2026, 12, 30))
    lagret = json.loads((tmp_path / "X.json").read_text())
    assert lagret == ut and lagret["oppdatert"] == "30.12.2026" and lagret["kurs_da"] == 12.5
    assert lagret["makro"].count("\n\n") == 7 and lagret["kort"].startswith("Omsetningen steg 5 %")
    assert lagret["beskrivelse"] == "Selskapet lager maskiner."


def test_utdrag_kutter_standardtekst():
    tekst = "Resultater\n" + "Omsetningen steg.\n" * 200 + "About Selskapet\nSelskapet lager maskiner."
    u = makro.utdrag(tekst)
    assert u.endswith("Omsetningen steg.") and "About" not in u


def test_fcf_tabell_som_aksjesiden():
    r = {"kurs": 14.75, "fcf_per_aksje": 4.605247, "krav": 0.12, "evig_vekst": 0.02, "vekst": 0.0, "normalisert": True,
         "fcf_per_aksje_siste": 5.67}
    t = tekster.fcf_tabell(r)
    assert "forutsetter −20,5 % i året" in t and "FCF/aksje om fem år 1,46" in t
    assert "−3,0 % | 3,95 | 36,17" in t and "−8,0 % | 3,04 | 27,87" in t   # samme som scenariene på aksjesiden for DXC
    assert "ingen tabell" in tekster.fcf_tabell({"kurs": 10, "fcf_per_aksje": -1, "krav": 0.09, "evig_vekst": 0.03})


def test_tekst_fra_html():
    t = makro._tekst("<p>Revenue&nbsp;rose</p><table><tr><td>Q3</td><td>$5</td></tr></table><script>x</script>")
    assert t.splitlines() == ["Revenue rose", "Q3 | $5"]
