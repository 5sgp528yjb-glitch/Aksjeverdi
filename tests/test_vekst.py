import pytest
from aksjeverdi import vekst


def test_nvidia_dempes_til_30():
    fcf = [4.7, 8.0, 3.8, 27, 60.9, 97]      # mrd USD, ekte hypervekst beholdes
    v, hist, grunn = vekst.velg_vekst(fcf, fcf, 0.013)
    assert hist > 0.5
    assert v == pytest.approx(0.30)


def test_modent_selskap_beholder_nesten_all_vekst():
    serie = [100, 105, 110, 116, 121, 127]
    v, hist, _ = vekst.velg_vekst(serie, serie, 0.013)
    assert hist == pytest.approx(0.049, abs=0.002)
    assert v == pytest.approx(0.9 * hist)


def test_engangsutslag_siste_aar_tas_ut():
    serie = [100, 105, 110, 116, 121, 360]    # 3x ett år (som i Orkla-eksempelet)
    v, hist, grunn = vekst.velg_vekst(serie, serie, 0.013)
    assert hist < 0.06 and "unormalt" in grunn


def test_engangsutslag_midt_i():
    s, ut = vekst.fjern_unormale([100, 105, 330, 112, 118])
    assert s[2] == 105 and ut == [2]


def test_underskudd_halverer():
    serie = [100, 105, 110, 116, 121, 127]
    v, _, grunn = vekst.velg_vekst(serie, serie, 0.04)
    assert "halvert" in grunn and v < 0.03


def test_overstyring(tmp_path):
    f = tmp_path / "o.csv"
    f.write_text("# kommentar\nticker;vekst;utbyttevekst;g;kommentar\nnvda;30;;3;forsiktig\n", encoding="utf-8")
    o = vekst.les_overstyring(str(f))
    assert o["NVDA"] == {"vekst": 0.30, "g": 0.03, "kommentar": "forsiktig"}


def test_normalisert_siste():
    assert vekst.normalisert_siste([100, 105, 110, 116, 121, 360]) == 121
    assert vekst.normalisert_siste([5.8, 8.1, 3.8, 27, 60.9, 96.7]) == 96.7
