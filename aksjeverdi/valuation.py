"""Knuts forenklede aksjeverdsettelse (etter NVIDIA-dokumentet 16.12.2026, korrigert).

P = basis * (1 - g/ROE) / (r - g), der r = rf + risikopåslag og
basis = min(EPS, FCF per aksje).
"""
from dataclasses import dataclass, field

RISIKOFRI_RENTE = 0.05    # rf, det du kan få i banken uten risiko
CAGR_KRAV = 0.12          # tommelfingerregel 12-15 %
TOLERANSE = 0.05          # varsle når kurs <= verdi * (1 + 5 %)
MAKS_GJELD = 0.40         # gjeld / egenkapital
G_SEKTOR = {"syklisk": 0.01, "moden": 0.025, "kvalitet": 0.03}
MAKS_5AARS_VEKST = 0.30


def risikopaaslag(resultater_7aar):
    """Driftsresultat for (inntil) 7 år, eldst først."""
    r = list(resultater_7aar)[-7:]
    underskudd = sum(1 for x in r if x < 0)
    fall = sum(1 for a, b in zip(r, r[1:]) if b < a)
    if underskudd > 3: return 0.13
    if underskudd >= 2: return 0.07
    if underskudd == 1: return 0.04
    if fall >= 1: return 0.027
    return 0.013


def cagr(start, slutt, aar):
    if start is None or slutt is None or start <= 0 or slutt <= 0 or aar <= 0:
        return None
    return (slutt / start) ** (1 / aar) - 1


def verdi(basis_ps, g, roe, r):
    if r - g <= 0:
        raise ValueError("r må være større enn g")
    return basis_ps * (1 - g / roe) / (r - g)


def sum_utbytte_5aar(utbytte_ps, utbyttevekst):
    """Sum av de neste 5 årlige utbyttene (neste utbytte medregnet veksten)."""
    if utbytte_ps <= 0:
        return 0.0
    if not utbyttevekst:
        return utbytte_ps * 5
    v = utbyttevekst
    return utbytte_ps * (1 + v) * ((1 + v) ** 5 - 1) / v


@dataclass
class Resultat:
    r: float; g: float; basis: float; verdi_idag: float; sikkerhetsmargin: float
    verdi_5aar: float; cagr_5aar: float; verdiskapning: float; kjopskurs: float
    flagg: list = field(default_factory=list); varsle: bool = False


def verdsett(kurs, eps, fcf_ps, roe, resultater_7aar, sektor,
             vekst_5aar, utbytte_ps=0.0, utbyttevekst=0.0, gjeld_ek=None,
             rf=RISIKOFRI_RENTE, cagr_krav=CAGR_KRAV, toleranse=TOLERANSE, g=None):
    flagg = []
    r = rf + risikopaaslag(resultater_7aar)
    g = G_SEKTOR[sektor] if g is None else g
    basis = min(eps, fcf_ps)                 # sjekk 1: kontantstrøm
    verdiskapning = roe - r                  # sjekk 2/2.1
    if roe <= r:
        g = 0.0; flagg.append("ROE <= r: g satt til 0")
    if verdiskapning < 0:
        flagg.append("Negativ verdiskapning - forkast")
    if basis <= 0:
        flagg.append("Negativ inntjening/FCF")
    v0 = verdi(basis, g, roe, r)
    vekst = min(vekst_5aar, MAKS_5AARS_VEKST)
    v5 = verdi(basis * (1 + vekst) ** 5, g, roe, r) + sum_utbytte_5aar(utbytte_ps, utbyttevekst)
    c5 = cagr(kurs, v5, 5)
    kjopskurs = v5 / (1 + cagr_krav) ** 5 if v5 > 0 else 0.0   # kurs som gir akkurat CAGR-kravet
    if gjeld_ek is not None and gjeld_ek > MAKS_GJELD:
        flagg.append(f"Høy gjeld: {gjeld_ek:.0%} av EK")
    if v0 > 10 * kurs:
        flagg.append("Urealistisk høy verdi - sjekk tallene")
    varsle = (v0 <= 10 * kurs and verdiskapning > 0 and basis > 0 and v0 > 0
              and kurs <= v0 * (1 + toleranse)
              and c5 is not None and c5 >= cagr_krav)
    margin = 1 - kurs / v0 if v0 > 0 else float("-inf")
    return Resultat(r, g, basis, v0, margin, v5, c5, verdiskapning, kjopskurs, flagg, varsle)
