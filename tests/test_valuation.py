import pytest
from aksjeverdi.valuation import risikopaaslag, sum_utbytte_5aar, verdi, verdsett


def test_risikopaaslag():
    assert risikopaaslag([1, 2, 3, 4, 5, 6, 7]) == 0.013
    assert risikopaaslag([1, 2, 1, 4, 5, 6, 7]) == 0.027
    assert risikopaaslag([1, -2, 3, 4, 5, 6, 7]) == 0.04
    assert risikopaaslag([1, -2, -3, 4, 5, 6, 7]) == 0.07
    assert risikopaaslag([-1, -2, -3, -4, 5, 6, 7]) == 0.13


def test_nvidia_eksempel_fra_dokumentet():
    # FCF/aksje 4,04, ROE 100 %, r = 5 % + 1,3 %, g = 3 %  ->  ca. 119 USD
    assert verdi(4.04, 0.03, 1.0, 0.063) == pytest.approx(118.75, abs=0.01)
    # 5 år: FCF 15 -> ca. 441 USD, pluss utbytte ca. 9,5
    assert verdi(15, 0.03, 1.0, 0.063) == pytest.approx(440.9, abs=0.1)
    assert sum_utbytte_5aar(0.81, 0.30) == pytest.approx(9.5, abs=0.05)


def test_verdsett_nvidia():
    res = verdsett(kurs=123.28, eps=4.5, fcf_ps=4.04, roe=1.0, resultater_7aar=[1, 2, 3, 4, 5, 6, 7],
                   sektor="kvalitet", vekst_5aar=0.30, utbytte_ps=0.81, utbyttevekst=0.30, gjeld_ek=0.458)
    assert res.r == pytest.approx(0.063)
    assert res.basis == 4.04                      # FCF lavere enn EPS -> bruk FCF
    assert res.verdi_idag == pytest.approx(118.75, abs=0.01)
    assert res.sikkerhetsmargin == pytest.approx(-0.038, abs=0.001)   # 3,8 % overpriset
    assert any("Høy gjeld" in f for f in res.flagg)
    assert res.cagr_5aar > 0.12
    assert res.varsle                             # innenfor 5 % av verdi og CAGR > 12 %


def test_negativ_verdiskapning_gir_ikke_varsel():
    res = verdsett(10, 1, 1, 0.05, [1] * 7, "moden", 0.1)
    assert res.g == 0 and not res.varsle
