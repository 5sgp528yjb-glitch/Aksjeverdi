"""Valg av vekst de neste 5 årene, slik Knut gjør det for hånd.

1. Historisk vekst måles robust: unormale år (f.eks. 3x inntjening ett år) tas ut,
   og både FCF og resultat sjekkes. Den laveste av dem brukes (margin).
2. Veksten dempes mer jo høyere den er: et modent selskap med 6 % vekst beholder nesten
   alt, mens 50 % (NVIDIA) blir ca. 30 %. Aldri over 30 %.
3. Selskaper med underskudd i perioden får veksten halvert.
4. Overstyring per selskap i overstyring.csv vinner alltid.
"""
import csv, os
from statistics import median

MAKS = 0.30
UNORMAL = 2.0     # et år som er over 2x eller under 1/2x av nabo-årene regnes som unormalt


def fjern_unormale(serie):
    """Tar ut engangsutslag, som Knut gjør («tar heller forrige år som var moderat»).

    - Et år midt i serien som er over 2x (eller under 1/2) av begge nabo-årene, er et utslag.
    - Siste år regnes som utslag hvis det er over 2x året før og årene før var stabile
      (endringer innenfor ±30 %). Da brukes forrige år. Ekte vekstselskaper som NVIDIA,
      med store hopp flere år på rad, beholdes som de er.
    - Et unormalt lavt første år (under halvparten av de to neste) erstattes med året etter,
      så det ikke blåser opp veksten.
    """
    s = list(serie)
    ut = []
    for i in range(1, len(s) - 1):
        a, v, b = s[i - 1], s[i], s[i + 1]
        if min(a, v, b) > 0 and (v > UNORMAL * max(a, b) or v < min(a, b) / UNORMAL):
            s[i] = a; ut.append(i)
    if len(s) >= 4 and min(s[-4:]) > 0:
        stabil = all(abs(y / x - 1) <= 0.30 for x, y in zip(s[-4:-2], s[-3:-1]))
        if stabil and s[-1] > UNORMAL * s[-2]:
            s[-1] = s[-2]; ut.append(len(s) - 1)
    if len(s) >= 3 and min(s[:3]) > 0 and s[0] < min(s[1], s[2]) / UNORMAL:
        s[0] = s[1]; ut.append(0)
    return s, ut


def hist_vekst(serie):
    """Robust historisk vekst per år. Gir (vekst, antall unormale år) eller (None, 0)."""
    if len(serie) < 3:
        return None, 0
    s, unormale = fjern_unormale(serie)
    if s[0] <= 0 or s[-1] <= 0:
        # start eller slutt negativ: bruk median av årlige endringer der begge år er positive
        endringer = [b / a - 1 for a, b in zip(s, s[1:]) if a > 0 and b > 0]
        return (median(endringer) if len(endringer) >= 2 else None), len(unormale)
    cagr = (s[-1] / s[0]) ** (1 / (len(s) - 1)) - 1
    endringer = [b / a - 1 for a, b in zip(s, s[1:]) if a > 0 and b > 0]
    # laveste av snittvekst (CAGR) og typisk årsvekst (median) gir margin
    return (min(cagr, median(endringer)) if endringer else cagr), len(unormale)


def demp(v):
    """Trappetrinnsdemping: 0-10 % beholder 90 %, 10-30 % beholder 60 %, over 30 % beholder 45 %."""
    if v <= 0:
        return 0.0
    if v <= 0.10:
        d = 0.9 * v
    elif v <= 0.30:
        d = 0.09 + 0.6 * (v - 0.10)
    else:
        d = 0.21 + 0.45 * (v - 0.30)
    return min(d, MAKS)


def velg_vekst(fcf_serie, netto_serie, risikopaaslag):
    """Gir (vekst, historisk, forklaring)."""
    v_fcf, u_fcf = hist_vekst(fcf_serie)
    v_res, u_res = hist_vekst(netto_serie)
    kandidater = [v for v in (v_fcf, v_res) if v is not None]
    if not kandidater:
        return 0.0, None, "ingen målbar vekst (negative tall), satt til 0"
    hist = min(kandidater)
    deler = [f"hist. {hist:.0%} ({'FCF' if hist == v_fcf else 'resultat'}, laveste av FCF/resultat)"]
    if u_fcf or u_res:
        deler.append(f"{max(u_fcf, u_res)} unormalt år tatt ut")
    v = demp(hist)
    if hist > 0:
        deler.append(f"dempet til {v:.0%}")
    if risikopaaslag >= 0.04:
        v /= 2
        deler.append(f"halvert pga. underskudd → {v:.0%}")
    return v, hist, ", ".join(deler)


def velg_utbyttevekst(utbytte_serie):
    v, _ = hist_vekst(utbytte_serie)
    return 0.0 if v is None else demp(v)


def les_overstyring(sti="overstyring.csv"):
    """ticker;vekst;utbyttevekst;g;kommentar – tall i prosent, tomt felt = automatisk."""
    if not os.path.exists(sti):
        return {}
    ut = {}
    with open(sti, encoding="utf-8") as f:
        for rad in csv.DictReader((l for l in f if not l.startswith("#")), delimiter=";"):
            t = (rad.get("ticker") or "").strip().upper()
            if not t:
                continue
            verdier = {}
            for k in ("vekst", "utbyttevekst", "g"):
                x = (rad.get(k) or "").strip().replace(",", ".")
                if x:
                    verdier[k] = float(x) / 100
            verdier["kommentar"] = (rad.get("kommentar") or "").strip()
            ut[t] = verdier
    return ut
