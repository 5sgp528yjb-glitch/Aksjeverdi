import json
from datetime import date

from aksjeverdi import makro, tekster

GOD = ("BESKRIVELSE:\nSelskapet lager maskiner.\n"
       "KORT:\nOmsetningen steg 5 %, og fri kontantstrøm økte 8 %. Dagens kurs forutsetter et fall på rundt 5 % i året, "
       "mens det mest sannsynlige er vekst på rundt 3 %, så aksjen ser billig ut.\n"
       "FØLG MED:\nOm ordreinngangen holder seg i neste kvartal.\n"
       "ENDRET:\nFørste analyse.\n"
       "ANSLAG:\n3\n"
       "MAKRO:\nSiste kvartal: Omsetningen steg 5 %.\n\n"
       "Bransje og økonomi: Renter betyr lite.\n\n"
       "Hvorfor kursen er lav: Markedet frykter lavere marginer.\n\n"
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


def test_deler_leser_alle_delene():
    d = tekster.deler(GOD)
    assert d["beskrivelse"] == "Selskapet lager maskiner." and d["folg"].startswith("Om ordreinngangen")
    assert d["endret"] == "" and d["anslag"] == 0.03 and d["makro"].startswith("Siste kvartal:")
    assert tekster.deler(GOD.replace("ANSLAG:\n3", "ANSLAG:\n−2,5 %"))["anslag"] == -0.025


def test_kontroller_godtar_riktig_oppsett():
    assert makro.kontroller(tekster.deler(GOD)) == []


def test_kontroller_finner_feil():
    d = {"beskrivelse": "Jeg tror selskapet er bra.", "kort": "", "folg": "", "endret": "", "anslag": None,
         "makro": "Kjøpskurs 50.\n\n- punkt"}
    feil = makro.kontroller(d, forrige=True)
    for ventet in ("personlige ord", "kjøpskurs", "avsnitt", "punktliste", "kortversjonen mangler", "FØLG MED mangler",
                   "ENDRET mangler", "ANSLAG mangler"):
        assert any(ventet in f for f in feil), ventet


def test_kontroller_krever_etiketter_kontantstrom_og_hva_kursen_forutsetter():
    d = tekster.deler(GOD)
    avsnitt = d["makro"].split("\n\n")
    feil = makro.kontroller({**d, "makro": "\n\n".join(avsnitt[:3] + ["Fri kontantstrøm nå: Driften gikk bra.", avsnitt[4],
                                                                     "Konklusjon: Aksjen ser billig ut."])})
    assert any("forutsetter" in f for f in feil) and any("fri kontantstrøm per aksje" in f for f in feil)
    feil = makro.kontroller({**d, "makro": d["makro"].replace("Hvorfor kursen er lav: ", "")})
    assert feil == ["avsnitt 3 skal begynne med «Hvorfor kursen er lav:»"]
    feil = makro.kontroller({**d, "makro": d["makro"].replace("Samlet ser", "Kursen er 40 % under beregnet verdi. Samlet ser")})
    assert feil == ["nevner modellens beregnede verdi eller verdien med margin"]


def test_kortversjonen_og_endringene_er_uten_belop():
    d = tekster.deler(GOD)
    k = d["kort"]
    assert makro.kontroller({**d, "kort": k.replace("Omsetningen steg 5 %", "Omsetningen steg til 1,42 milliarder dollar")}) == [
        "kortversjonen har beløp: 1,42 milliarder dollar"]
    assert makro.kontroller({**d, "kort": k + " Kursen er 14,75 dollar."}) == ["kortversjonen har beløp: 14,75 dollar"]
    assert makro.kontroller({**d, "endret": "Kursen falt til 12 dollar."}) == ["endret har beløp: 12 dollar"]
    assert any("ett avsnitt" in f for f in makro.kontroller({**d, "kort": k + "\n\nMer."}))
    assert any("høyst" in f for f in makro.kontroller({**d, "kort": k + " ord" * 130}))
    assert makro.kontroller({**d, "kort": k.replace("Dagens kurs forutsetter", "Kursen viser")}) == [
        "kortversjonen sier ikke hva dagens kurs forutsetter"]


def test_lagre_skriver_json_og_husker_forrige_analyse(tmp_path, monkeypatch):
    monkeypatch.setattr(tekster, "MAPPE", str(tmp_path))
    monkeypatch.setattr(makro, "BUFFER", str(tmp_path / "buffer"))
    r = {"ticker": "X", "kurs": 12.5, "fcf_per_aksje": 1.0, "krav": 0.09, "evig_vekst": 0.03}
    ut = makro.lagre(r, GOD, "claude-opus-5-5", idag=date(2026, 12, 30))
    lagret = json.loads((tmp_path / "X.json").read_text())
    assert lagret == ut and lagret["oppdatert"] == "30.12.2026" and lagret["kurs_da"] == 12.5
    assert lagret["makro"].count("\n\n") == 5 and lagret["kort"].startswith("Omsetningen steg 5 %")
    assert lagret["anslag"] == 0.03 and lagret["forutsetter"] is not None and "endret" not in lagret and "historikk" not in lagret
    from aksjeverdi.kvalitet import verdi_med_vekst
    assert lagret["verdi"] == round(verdi_med_vekst(1.0, 0.03, 0.09, 0.03), 2)   # verdien med mest sannsynlig vekst

    # Rettes samme dag: erstattes, uten historikk
    assert "historikk" not in makro.lagre(r, GOD, "claude-opus-5-5", idag=date(2026, 12, 30))

    # Neste måned: ENDRET må være med, og forrige analyse legges først i historikken
    try:
        makro.lagre({**r, "kurs": 11.0}, GOD, "claude-opus-5-5", idag=date(2027, 1, 30))
        assert False, "skulle krevd ENDRET"
    except ValueError as e:
        assert "ENDRET mangler" in str(e)
    neste = GOD.replace("ENDRET:\nFørste analyse.", "ENDRET:\nIngen ny kvartalsrapport. Kursen har falt 12 %.")
    ut = makro.lagre({**r, "kurs": 11.0}, neste, "claude-opus-5-5", idag=date(2027, 1, 30))
    assert ut["endret"].startswith("Ingen ny kvartalsrapport") and ut["kurs_da"] == 11.0
    assert ut["historikk"] == [{"dato": "30.12.2026", "kurs": 12.5, "forutsetter": lagret["forutsetter"], "anslag": 0.03,
                                "verdi": lagret["verdi"]}]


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


def test_nokkeltall_kvartal_regner_fjerde_kvartal_og_hittil_i_aar():
    def p(start, slutt, val, form="10-Q"):
        return {"start": start, "end": slutt, "val": val, "form": form, "filed": slutt}
    fakta = {"facts": {"us-gaap": {
        "Revenues": {"units": {"USD": [p("2025-01-01", "2025-12-31", 400e6, "10-K"), p("2025-01-01", "2025-09-30", 290e6),
                                       p("2024-01-01", "2024-12-31", 360e6, "10-K"), p("2024-01-01", "2024-09-30", 270e6)]}},
        "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": [p("2025-01-01", "2025-12-31", 80e6, "10-K"),
                                                                         p("2024-01-01", "2024-12-31", 100e6, "10-K")]}},
        "WeightedAverageNumberOfDilutedSharesOutstanding": {"units": {"shares": [p("2025-01-01", "2025-12-31", 97e6, "10-K"),
                                                                                  p("2024-01-01", "2024-12-31", 100e6, "10-K")]}},
    }}}
    linjer = makro.nokkeltall_kvartal(fakta)
    assert linjer[0] == "Nøkkeltall fra SEC (XBRL), siste periode til 2025-12-31, beløp i USD:"
    assert "Omsetning 110,0 mill. (i fjor 90,0 mill., +22,2 %)" in linjer[1]       # fjerde kvartal = året minus ni måneder
    assert "(12 mnd)" in linjer[2] and "Kontantstrøm fra drift 80,0 mill. (i fjor 100,0 mill., −20,0 %)" in linjer[2]
    assert linjer[3] == "Utvannet antall aksjer i snitt siste periode: 97,0 millioner (−3,0 % på 1 år)."
    assert makro.nokkeltall_kvartal({"facts": {}}) == []


def test_fcf_aar_regner_ut_siste_12_maaneder():
    # Utgangspunktet er snittet av siste 12 måneder og de to siste årene: (6,30 + 6,30 + 5,60) / 3 = 6,0667.
    r = {"fcf_per_aksje": 6.0667, "normalisert": False}
    h = {"aar": [2023, 2024, 2025, 2026], "fcf_ps": [1.31, 4.247, 5.6, 6.3]}
    linje = makro.fcf_aar(r, h)[0]
    assert "2023 1,31, 2024 4,25, 2025 5,60, 2026 6,30" in linje
    assert "siste 12 måneder omtrent 6,30" in linje
    assert makro.fcf_aar(r, {"aar": [2026], "fcf_ps": [6.3]}) == []


def test_fcf_tabell_beskriver_snittet():
    r = {"fcf_per_aksje": 2.0, "krav": 0.09, "evig_vekst": 0.03, "kurs": 30.0, "vekst": 0.05}
    assert "snittet av siste 12 måneder og de to siste hele regnskapsårene" in tekster.fcf_tabell(r)


def test_scenarier_gir_samme_verdi_fra_utgangspunktet():
    from aksjeverdi import kvalitet
    r = {"fcf_per_aksje": 2.0, "kurs": 40.0, "krav": 0.09, "evig_vekst": 0.03}
    u = makro.scenarier(r, 3.0, [0.05, -0.02], krav=0.08)
    assert u["utgangspunkt"] == "mye lavere enn"
    assert abs(kvalitet.verdi_med_vekst(2.0, u["forutsetter"], 0.09, 0.03) - 40.0) < 1e-6
    for s in u["scenarier"]:
        assert abs(s["verdi"] - kvalitet.verdi_med_vekst(3.0, s["vekst"], 0.09, 0.03)) < 1e-9
        assert abs(kvalitet.verdi_med_vekst(2.0, s["fra_utgangspunkt"], 0.09, 0.03) - s["verdi"]) < 1e-6
        assert s["verdi_annet_krav"] > s["verdi"]
        assert s["anslag"] * 2 == round(s["anslag"] * 2)


def test_sammenlign_og_vurdering():
    assert makro.sammenlign(1.0, 1.02) == "omtrent det samme som"
    assert makro.sammenlign(0.95, 1.0) == "litt lavere enn"
    assert makro.sammenlign(1.2, 1.0) == "høyere enn"
    assert makro.sammenlign(0.5, 1.0) == "mye lavere enn"
    assert [makro.vurdering(k, 100) for k in (80, 88, 100, 112, 130)] == ["billig", "litt billig", "rimelig priset", "litt dyr", "dyr"]
