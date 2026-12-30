"""Kvalitetsfilter og verdi med de backtestede reglene (modell.py), forklart på norsk.

Reglene er de samme som i backtesten 2014–2026 (tråden «Kjør bred backtest med ekte data»):
et selskap er en kvalitetsaksje bare når alle seks kriteriene er oppfylt. Verdien er en enkel
kontantstrømsverdi med avkastningskrav etter risiko (8,5 % svært trygge, 9 % vanlige, 11 % gjeldstunge,
12 % sykliske), og verdien med margin er verdien minus 20 % sikkerhetsmargin. Sykliske selskaper verdsettes på
snittet av 5-7 års fri kontantstrøm per aksje. Veksten måles både over 6 og inntil 10 år, så kortvarige hopp dempes.
"""
from . import modell, sec_inputs, xbrl_gjeld
from .edgar import ManglerData

RABATT = 0.20


def _p(x, fortegn=False):
    """Prosent på norsk: 23 %, 3,7 %, −3,7 %."""
    if x is None:
        return "–"
    t = f"{x * 100:{'+' if fortegn else ''}.{0 if abs(x) >= 0.1 else 1}f}"
    return t.replace("-", "−").replace(".", ",") + " %"


def _forklar(k, d):
    """Tekst til testene for drift, kontantstrøm og vekst. Skiller mellom dårlige tall og tall som mangler hos SEC."""
    fcf = [None if c is None else c - abs(x or 0) - abs(s or 0) for c, x, s in zip(d["cfo"], d["capex"], d["sbc"])]
    fem = [x for x in fcf[1:6] if x is not None]
    if k["ok_drift"]:
        drift = "ja"
    else:
        drift = "ett eller flere år med underskudd" if any(x is not None and x <= 0 for x in d["opinc_y"][:5]) else "driftsresultatet mangler i tallene fra SEC"
    if k["ok_fcf"]:
        kontant = "ja"
    elif len(fem) >= 4 and sum(x > 0 for x in fem) >= len(fem) - 1:
        kontant = "negativ siste 12 måneder" if fcf[0] is not None else "tall for siste 12 måneder mangler"
    else:
        kontant = "for mange år uten fri kontantstrøm" if len(fem) >= 4 else "kontantstrømmen mangler i tallene fra SEC"
    if k["ghist"] is not None:
        return drift, kontant, f"{_p(k['ghist'], k['ghist'] < 0)} i året siste 3 år mot de 3 før"
    a = fcf_per_aksje_aar(d)
    ny, gml = modell.avg(a[:3]), modell.avg(a[3:6])
    if ny is None or gml is None:
        vekst = "kan ikke måles, tall mangler"
    elif ny > 0:
        vekst = "positiv siste 3 år, men ikke de 3 før"
    elif k["ok_vekst"]:   # testen er bestått når underskuddet er mindre enn før
        vekst = "fortsatt negativ, men bedre enn de 3 før"
    else:
        vekst = "ikke positiv de siste 3 årene"
    return drift, kontant, vekst


def _tekster(k, d, merknad=""):
    drift, kontant, vekst = _forklar(k, d)
    return [
        ("ok_roic", "Høy avkastning på kapitalen (ROIC minst 12 %)", "kan ikke måles, tall mangler" if k["roic"] is None else f"median siste 5 år: {_p(k['roic'])}"),
        ("ok_drift", "Driftsoverskudd hvert av de siste 5 årene", drift),
        ("ok_fcf", "Positiv fri kontantstrøm (høyst ett svakt år)", kontant),
        ("ok_vekst", "Voksende fri kontantstrøm per aksje", vekst),
        ("ok_gjeld", "Moderat gjeld (under 3 års fri kontantstrøm)",
         ("mer kontanter enn gjeld" if k["ok_gjeld"] and (k["gjeld_fcf"] is None or k["gjeld_fcf"] <= 0) else
          "gjeld uten fri kontantstrøm" if k["gjeld_fcf"] is None else f"{k['gjeld_fcf']:.1f} år".replace(".", ",")) + merknad),
        ("ok_aksjer", "Lite utvanning (aksjeantall maks +2 % i året)",
         "ukjent" if k["utvanning"] is None else f"{_p(k['utvanning'], True)} i året"),
    ]


# Vekstperioden: modellen (og backtesten) har vekst i 5 år. Fanen «10 år» på nettsiden er en speiling av modellen
# med vekst i 10 år. Etter vekstperioden går veksten gradvis mot evig vekst over NED_AAR år i begge.
VEKST_AAR, VEKST_AAR_LANG, NED_AAR = 5, 10, 5


def verdi_med_vekst(base, g, r=None, evig=modell.G_EVIG, aar=VEKST_AAR):
    """Samme verdimodell som modell.py: vekst g i aar år (5, eller 10 i fanen «10 år»), gradvis mot evig vekst
    (2, 3 eller 3,2 % etter posisjon) de neste 5 årene, diskontert med avkastningskravet r (standard 9 %).
    Nettsiden regner likt (verdiMedVekst i site/egne.js og verdiIdag i site/aksje.html)."""
    r = modell.R_KRAV if r is None else r
    if base is None or base <= 0:
        return None
    slutt = aar + NED_AAR
    v, cf = 0, base
    for t in range(1, slutt + 1):
        gt = g if t <= aar else g - (g - evig) * (t - aar) / NED_AAR
        cf *= 1 + gt
        v += cf / (1 + r) ** t
    return v + cf * (1 + evig) / (r - evig) / (1 + r) ** slutt


# Avkastningskrav etter hvor trygt selskapet er (backtestet 2014-2026, variant G). Sikkerhetsmarginen er fast 20 %.
KRAV_TRYGG, KRAV_VANLIG, KRAV_GJELD, KRAV_SYKLISK = 0.085, 0.09, 0.11, 0.12
SYKLISKE_SEKTORER = {"Energy", "Materials"}


def fcf_per_aksje_aar(d):
    """Fri kontantstrøm per aksje for hele år, nyeste først."""
    ut = []
    for i in range(1, len(d["years"]) + 1):
        c, sh = d["cfo"][i], d["shares"][i]
        ut.append(None if c is None or not sh else (c - abs(d["capex"][i] or 0) - abs(d["sbc"][i] or 0)) / sh)
    return ut


# Evig vekst etter selskapets posisjon. Skal ikke overstige forventet nominell BNP-vekst i USA.
# Bare et lite tillegg for sterk: høy ROIC kan allerede ha gitt 8,5 % avkastningskrav.
G_EVIG_POSISJON = {"svak": 0.02, "vanlig": modell.G_EVIG, "sterk": 0.032}


def posisjon(d):
    """(posisjon, begrunnelse) ut fra omsetning, driftsmargin og avkastning på kapitalen.

    Svak: omsetningen har vokst under 2 % i året de siste 5 årene, eller driftsmarginen har falt over 2 prosentpoeng
    (snitt siste 3 år mot de 3 eldste av inntil 10).
    Sterk: omsetningen har vokst minst 5 % i året, ROIC har vært minst 20 % i minst 80 % av årene (minst 8 år), og
    driftsmarginen har falt høyst 1 prosentpoeng. Har omsetningen falt siste 12 måneder, er selskapet ikke sterkt.
    Gjeld og stabilitet er ikke med, fordi de allerede ligger i avkastningskravet."""
    marginer = [o / v for o, v in zip(d["opinc_y"][:10], d["rev_y"][:10]) if o is not None and v]
    oms = list(d["rev_y"][:6])
    while oms and oms[-1] is None:
        oms.pop()
    if len(marginer) < 6 or len(oms) < 4 or not oms[0] or oms[0] <= 0 or oms[-1] <= 0:
        return "vanlig", None
    vekst = (oms[0] / oms[-1]) ** (1 / (len(oms) - 1)) - 1
    fall = modell.avg(marginer[-3:]) - modell.avg(marginer[:3])
    if vekst < 0.02:
        return "svak", f"omsetningen har endret seg {_p(vekst, True)} i året siste {len(oms) - 1} år"
    if fall > 0.02:
        return "svak", f"driftsmarginen har falt {fall * 100:.1f} prosentpoeng".replace(".", ",")
    roic = []
    for i, (op, ek, gj, ka) in enumerate(zip(d["opinc_y"][:10], d["eq_y"], d["debt_y"], d["cash_y"])):
        if op is not None and ek is not None:
            ic = ek + gj - ka
            roic.append(modell.etter_skatt(d, i) / ic if ic > 0 else (1.0 if op > 0 else -1.0))
    hoy = sum(x >= 0.20 for x in roic)
    a, b = d.get("omsetning_ttm"), d.get("omsetning_ttm_for")
    faller = bool(a and b and a < b)
    if not faller and vekst >= 0.05 and fall <= 0.01 and len(roic) >= 8 and hoy >= 0.8 * len(roic):
        return "sterk", (f"omsetningen har vokst {_p(vekst)} i året siste {len(oms) - 1} år, avkastningen på kapitalen var "
                         f"minst 20 % i {hoy} av {len(roic)} år, og driftsmarginen har holdt seg")
    return "vanlig", None


HOPP_OMSETNING = 0.30   # så sterk omsetningsvekst på ett år skyldes ofte et oppkjøp


def vekst_lang(aar):
    """(årlig vekst, antall år) i fri kontantstrøm per aksje over inntil 10 år: snittet av de siste 3 årene mot
    snittet av de 3 eldste. Er de eldste årene null eller negative, brukes en kortere periode (minst 6 år).
    Krever minst 6 år med fri kontantstrøm. Tomme år behandles som i kort vekst (modell.snitt3)."""
    a = aar[:10]
    if sum(x is not None for x in a) < 6:
        return None, None
    ny = modell.snitt3(a[:3])
    if ny is None or ny <= 0:
        return None, None
    for n in range(len(a), 5, -1):
        gml = modell.snitt3(a[n - 3:n])
        if gml and gml > 0:
            return (ny / gml) ** (1 / (n - 3)) - 1, n
    return None, None


def historisk_vekst(kort, lang, vekst_naa):
    """Historisk vekst brukt i verdien (0-15 %). Har veksten vært høyere de siste årene enn over den lange perioden,
    brukes middelverdien av de to. Har omsetningen hoppet over 30 % på ett år (ofte oppkjøp), brukes bare den lange.
    Har veksten avtatt, brukes den korte, slik at gammel høy vekst aldri øker verdien.
    Kan lang vekst ikke måles, brukes bare den korte, med tak på 10 % (5 % etter et hopp i omsetningen)."""
    hopp = vekst_naa is not None and vekst_naa > HOPP_OMSETNING
    if lang is None:
        return min(max(kort or 0, 0), modell.G_TAK_KORT_HOPP if hopp else modell.G_TAK_KORT)
    tak = lambda g: min(max(g or 0, 0), modell.G_TAK)
    k, l = tak(kort), tak(lang)
    if l >= k:
        return k
    return l if hopp else (k + l) / 2


def syklisk(sektor, aar):
    """Energi og materialer, eller fri kontantstrøm per aksje som svinger mye de siste 7 årene:
    minst ett år med null eller negativ, eller minst to fall på over 25 % fra året før."""
    if sektor in SYKLISKE_SEKTORER:
        return True
    a = [x for x in aar[:7] if x is not None]
    if any(x <= 0 for x in a):
        return True
    return sum(1 for i in range(len(a) - 1) if a[i + 1] > 0 and a[i] / a[i + 1] - 1 < -0.25) >= 2


def risikonivaa(k, d, er_syklisk, aar):
    """(krav, nivå, begrunnelse). Svært trygg: netto kontanter eller gjeld under 1 års FCF, positiv FCF
    alle år (minst 8), ROIC minst 20 % og ikke syklisk. Syklisk: 12 %, også med høy gjeld. Gjeld over 2 års FCF: 11 %."""
    gf = k.get("gjeld_fcf")
    if er_syklisk:
        return KRAV_SYKLISK, "syklisk", "kontantstrømmen svinger med konjunkturene"
    if gf is not None and gf > 2:
        return (KRAV_GJELD, "gjeldstung", f"netto gjeld er {gf:.1f} års fri kontantstrøm".replace(".", ",", 1)
                + "; over 2 år regnes som høyt, og over 3 år er selskapet ikke en kvalitetsaksje")
    a10 = [x for x in aar[:10] if x is not None]
    netto_kontant = (d["debt_y"][0] - d["cash_y"][0]) <= 0
    if ((netto_kontant or (gf is not None and gf <= 1)) and len(a10) >= 8 and all(x > 0 for x in a10)
            and (k.get("roic") or 0) >= 0.20):
        return KRAV_TRYGG, "svært trygg", "lite gjeld, positiv fri kontantstrøm hvert år og høy avkastning på kapitalen"
    return KRAV_VANLIG, "vanlig", "verken svært trygg eller syklisk"


def _r(x, n=4):
    return None if x is None else round(x, n)


def historikk(d):
    """Årlige nøkkeltall for grafene på aksjesiden, eldst først."""
    ut = {k: [] for k in ("aar", "fcf_ps", "eps", "roic", "margin", "gjeld_ebitda", "rentedekning", "aksjer", "utbytte_ps")}
    n = len(d["years"])
    for i in reversed(range(n)):
        sh = d["shares"][i + 1]
        cfo, capex, sbc = d["cfo"][i + 1], d["capex"][i + 1], d["sbc"][i + 1]
        fcf = None if cfo is None else cfo - abs(capex or 0) - abs(sbc or 0)
        op, q, gj, ka = d["opinc_y"][i], d["eq_y"][i], d["debt_y"][i], d["cash_y"][i]
        ic = (q or 0) + gj - ka
        ebitda = None if op is None else op + (d["dep_y"][i] or 0)
        rente = d["interest_y"][i]
        ut["aar"].append(d["years"][i])
        ut["fcf_ps"].append(_r(fcf / sh if fcf is not None and sh else None, 3))
        ut["eps"].append(_r(d["ni_y"][i] / sh if d["ni_y"][i] is not None and sh else None, 3))
        ut["roic"].append(_r(modell.etter_skatt(d, i) / ic if op is not None and q is not None and ic > 0 else None))
        ut["margin"].append(_r(op / d["rev_y"][i] if op is not None and d["rev_y"][i] else None))
        ut["gjeld_ebitda"].append(_r((gj - ka) / ebitda if ebitda and ebitda > 0 else None, 2))
        ut["rentedekning"].append(_r(op / rente if op is not None and rente and rente > 0 else None, 1))
        ut["aksjer"].append(_r(sh, 1))
        ut["utbytte_ps"].append(_r(abs(d["divpaid_y"][i]) / sh if d["divpaid_y"][i] and sh else 0, 3))
    return ut


def scenarier(base, vekst_hist, vekst_naa, r=None, evig=modell.G_EVIG):
    rader = [("Krymper 8 % i året", -0.08), ("Krymper 3 % i året", -0.03), ("Ingen vekst", 0.0), ("5 % vekst", 0.05)]
    if vekst_naa is not None:
        rader.append((f"Dagens vekst ({_p(vekst_naa, True)})", min(max(vekst_naa, -0.08), modell.G_TAK)))
    if vekst_hist is not None:
        rader.append((f"Historisk vekst ({_p(min(vekst_hist, modell.G_TAK))})", min(max(vekst_hist, 0), modell.G_TAK)))
    return [{"navn": n, "vekst": g, "verdi": _r(verdi_med_vekst(base, g, r, evig), 2)} for n, g in sorted(rader, key=lambda x: x[1])]


def vurder(cf, splitter=(), rabatt=RABATT, sektor=None, rapporter=None, alltid_syklisk=False, skatt=None):
    """rapporter: poster fra årsrapportenes balanse (xbrl_gjeld). Da telles all rentebærende gjeld,
    og 65 % av utlånene til kunder trekkes fra. alltid_syklisk: for bransjer som skipsfart.
    skatt: for oljeselskaper på norsk sokkel. ROIC regnes med skattekostnaden i regnskapet, og med denne satsen i år der den mangler."""
    d = sec_inputs.inputs(cf, splitter)
    if d is None or len(d["years"]) < 6:
        raise ManglerData("trenger minst 6 hele år med regnskap")
    if skatt is not None:
        d["skatt"], d["skatt_y"] = skatt, d["tax_y"]
    gjeld_brutto, fradrag = xbrl_gjeld.juster(d, rapporter) if rapporter else (None, 0.0)
    merknad = f" ({xbrl_gjeld.FRADRAG:.0%} av utlån til kunder er trukket fra)".replace("%", " %") if gjeld_brutto and fradrag > 0.1 * gjeld_brutto else ""
    k = modell.modell(d, rabatt=rabatt)
    # Grahams tall: høyeste kurs Graham ville betalt (P/E 15 x P/B 1,5 = 22,5). Bare til informasjon.
    eps, ek, aksjer = d["eps"][0], d["eq_y"][0], d["shares"][0]
    bvps = ek / aksjer if ek and aksjer else None
    # Ekstra gjeldsmål, bare til informasjon (som hos Simply Wall St og kredittbyråer)
    gj, kont, op = d["debt_y"][0], d["cash_y"][0], d["opinc_y"][0]
    ebitda = op + (d["dep_y"][0] or 0) if op is not None else None
    rente = d["interest_y"][0]
    gjeld_info = {
        "gjeld_ek": gj / ek if ek and ek > 0 else None,
        "netto_gjeld_ebitda": (gj - kont) / ebitda if ebitda and ebitda > 0 else None,
        "rentedekning": op / rente if op is not None and rente and rente > 0 else None,
    }
    graham = (22.5 * eps * bvps) ** 0.5 if eps and bvps and eps > 0 and bvps > 0 else None
    # Dagens vekst = omsetningsvekst siste 12 mnd. Beregnet verdi bygger på den laveste av historisk normalisert vekst (historisk
    # vekst dempet for hopp, se historisk_vekst) og dagens vekst.
    a, b = d.get("omsetning_ttm"), d.get("omsetning_ttm_for")
    vekst_naa = a / b - 1 if a and b and b > 0 else None
    tak = lambda g: min(max(g or 0, 0), modell.G_TAK)
    aar = fcf_per_aksje_aar(d)
    lang, lang_aar = vekst_lang(aar)
    g_hist = historisk_vekst(k["ghist"], lang, vekst_naa)
    g_naa = tak(vekst_naa) if vekst_naa is not None else g_hist
    g_bruk = min(g_hist, g_naa)
    # Sykliske selskaper verdsettes på snittet av 5-7 års fri kontantstrøm per aksje, ikke på toppen eller bunnen
    er_syklisk = alltid_syklisk or syklisk(sektor, aar)
    a7 = [x for x in aar[:7] if x is not None]
    snitt7 = sum(a7) / len(a7) if len(a7) >= 5 else None
    normalisert = er_syklisk and snitt7 is not None
    base = snitt7 if normalisert else k["base"]
    r, nivaa, grunn = risikonivaa(k, d, er_syklisk, aar)
    pos, pos_grunn = posisjon(d)
    evig = G_EVIG_POSISJON[pos]
    verdi_naa = verdi_med_vekst(base, g_naa, r, evig)
    verdi = verdi_med_vekst(base, g_bruk, r, evig)
    return {
        "kvalitet": bool(k["kvalitet"]),
        "antall_ok": k["antall_ok"],
        "kriterier": [{"navn": n, "ok": bool(k[f]), "tekst": t} for f, n, t in _tekster(k, d, merknad)],
        "verdi": verdi, "kjopskurs": None if verdi is None else verdi * (1 - rabatt),
        "verdi_hist": verdi_med_vekst(base, g_hist, r, evig), "verdi_naa": verdi_naa,
        "historikk": historikk(d), "scenarier": scenarier(base, k["ghist"], vekst_naa, r, evig),
        "evig_vekst": evig, "posisjon": pos, "posisjon_grunn": pos_grunn, "krav": r, "nivaa": nivaa, "nivaa_grunn": grunn, "syklisk": er_syklisk, "normalisert": normalisert,
        "fcf_per_aksje_siste": k["base"],
        "vekst": g_bruk, "vekst_hist": k["ghist"], "vekst_lang": lang, "vekst_lang_aar": lang_aar, "vekst_naa": vekst_naa, "fcf_per_aksje": base, "roic": k["roic"],
        "gjeld_brutto": gjeld_brutto, "gjeld_fradrag": fradrag or None,
        "aksjer": aksjer,   # antall aksjer siste 12 måneder (utvannet), i millioner, i samme enhet som kursen (ADR-er er regnet om)
        "regnskap": d["siste_rapport"], "graham_tall": graham, "eps": eps, "bok_per_aksje": bvps, **gjeld_info,
    }
