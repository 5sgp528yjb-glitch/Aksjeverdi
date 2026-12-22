"""Daglig screening av S&P 500 etter Knuts metode. Kjør: python -m aksjeverdi.screen"""
import argparse, csv, html, json, os, sys, time
from datetime import date
from . import edgar, kurser, telegram, universe, vekst
from .valuation import (CAGR_KRAV, RISIKOFRI_RENTE, TOLERANSE,
                        risikopaaslag, verdsett)

KVALITET_ROE = 0.20


def selskapstype(gics_sektor, roe, resultater_7aar):
    if gics_sektor in universe.SYKLISKE:
        return "syklisk"
    if roe >= KVALITET_ROE and risikopaaslag(resultater_7aar) <= 0.027:
        return "kvalitet"
    return "moden"


# Aksjeklasser der SEC-tallene er per A-aksje, mens kursen er for B-aksjen
AKSJEFAKTOR = {"BRK.B": 1500}
FINANS = {"Financials"}   # banker/forsikring: FCF gir ikke mening, bruk EPS


def analyser(selskap, pris, rf, cagr_krav, toleranse, overstyring, fakta=None):
    t = edgar.nokkeltall(fakta or edgar.hent_fakta(selskap["cik"]))
    if pris is None:
        raise edgar.ManglerData("fant ikke kurs")
    f = AKSJEFAKTOR.get(selskap["ticker"], 1)
    eps, fcf_ps, utb_ps = t["eps"] / f, vekst.normalisert_siste(t["fcf_serie"]) / t["aksjer"] / f, t["utbytte_ps"] / f
    if selskap["sektor"] in FINANS:
        fcf_ps = eps
    o = overstyring.get(selskap["ticker"], {})
    typ = selskapstype(selskap["sektor"], t["roe"], t["resultater_7aar"])
    rp = risikopaaslag(t["resultater_7aar"])
    v, hist, grunn = vekst.velg_vekst(t["fcf_serie"], t["netto_serie"], rp)
    if "vekst" in o:
        v, grunn = o["vekst"], f"overstyrt til {o['vekst']:.0%} (auto: {v:.0%}) {o['kommentar']}".strip()
    utbvekst = o.get("utbyttevekst", vekst.velg_utbyttevekst(t["utbytte_serie"]))
    res = verdsett(pris, eps, fcf_ps, t["roe"], t["resultater_7aar"], typ,
                   v, utb_ps, utbvekst, t["gjeld_ek"], rf=rf,
                   cagr_krav=cagr_krav, toleranse=toleranse, g=o.get("g"))
    return {**selskap, "type": typ, "kurs": pris, "periode": t["periode"],
            "eps": eps, "fcf_ps": t["fcf_ps"] / f, "basis": res.basis, "roe": t["roe"],
            "r": res.r, "g": res.g, "verdiskapning": res.verdiskapning,
            "vekst_hist": hist, "vekst_5aar": v, "vekst_grunn": grunn,
            "utbytte_ps": utb_ps, "utbyttevekst": utbvekst,
            "gjeld_ek": t["gjeld_ek"], "verdi_idag": res.verdi_idag,
            "sikkerhetsmargin": res.sikkerhetsmargin, "verdi_5aar": res.verdi_5aar,
            "cagr_5aar": res.cagr_5aar, "kjopskurs": res.kjopskurs,
            "flagg": "; ".join(res.flagg), "varsle": res.varsle}


def pst(x):
    return "–" if x is None else f"{x:.0%}" if abs(x) >= 0.1 else f"{x:.1%}"


def melding(kandidater, forrige, antall_ok, antall_feil):
    hode = f"<b>Aksjeverdi {date.today():%d.%m.%Y}</b>\n{antall_ok} selskaper verdsatt"
    if antall_feil:
        hode += f", {antall_feil} hoppet over (manglende data)"
    if not kandidater:
        return hode + ".\nIngen aksjer oppfyller kriteriene i dag."
    linjer = [hode + f". <b>{len(kandidater)} kandidater:</b>", ""]
    for k in kandidater:
        ny = "🆕 " if k["ticker"] not in forrige else ""
        linje = (f"{ny}<b>{k['ticker']}</b> {html.escape(k['navn'])}\n"
                 f"Kurs {k['kurs']:.2f} · verdi {k['verdi_idag']:.2f} (margin {pst(k['sikkerhetsmargin'])})\n"
                 f"CAGR 5 år {pst(k['cagr_5aar'])} · kurs som oppfyller CAGR-kravet {k['kjopskurs']:.2f}\n"
                 f"ROE {pst(k['roe'])} · r {pst(k['r'])} · g {pst(k['g'])}\n"
                 f"Vekst 5 år {pst(k['vekst_5aar'])}: {html.escape(k['vekst_grunn'])}")
        if k["flagg"]:
            linje += f"\n⚠️ {html.escape(k['flagg'])}"
        linjer.append(linje + "\n")
    return "\n".join(linjer)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tickers", help="kommaseparert liste, f.eks. NVDA,AAPL (standard: hele S&P 500)")
    ap.add_argument("--maks", type=int, help="bare de N første selskapene (for testing)")
    ap.add_argument("--ut", default="rapport", help="mappe for rapport og tilstand")
    ap.add_argument("--ingen-telegram", action="store_true")
    ap.add_argument("--rf", type=float, default=float(os.environ.get("RISIKOFRI_RENTE") or RISIKOFRI_RENTE))
    ap.add_argument("--cagr-krav", type=float, default=float(os.environ.get("CAGR_KRAV") or CAGR_KRAV))
    ap.add_argument("--toleranse", type=float, default=float(os.environ.get("TOLERANSE") or TOLERANSE))
    a = ap.parse_args(argv)

    selskaper = universe.sp500()
    if a.tickers:
        valgt = {t.strip().upper() for t in a.tickers.split(",")}
        selskaper = [s for s in selskaper if s["ticker"] in valgt]
    if a.maks:
        selskaper = selskaper[:a.maks]

    overstyring = vekst.les_overstyring()
    priser = kurser.kurser([s["ticker"] for s in selskaper])
    print(f"Fant kurs for {len(priser)} av {len(selskaper)} selskaper", file=sys.stderr)
    rader, feil = [], []
    for i, s in enumerate(selskaper, 1):
        try:
            rader.append(analyser(s, priser.get(s["ticker"]), a.rf, a.cagr_krav, a.toleranse, overstyring))
        except Exception as e:
            feil.append((s["ticker"], str(e)))
            print(f"[{i}/{len(selskaper)}] {s['ticker']}: hoppet over ({e})", file=sys.stderr)
        else:
            r = rader[-1]
            print(f"[{i}/{len(selskaper)}] {s['ticker']}: kurs {r['kurs']:.2f} verdi {r['verdi_idag']:.2f} "
                  f"CAGR {pst(r['cagr_5aar'])} vekst {pst(r['vekst_5aar'])} [{r['vekst_grunn']}]{' VARSEL' if r['varsle'] else ''}")
        time.sleep(0.12)  # SEC tillater maks 10 forespørsler i sekundet

    os.makedirs(a.ut, exist_ok=True)
    if rader:
        with open(os.path.join(a.ut, "verdsettelse.csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rader[0]))
            w.writeheader(); w.writerows(sorted(rader, key=lambda r: -(r["cagr_5aar"] or -9)))
    with open(os.path.join(a.ut, "hoppet_over.csv"), "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([("ticker", "grunn"), *feil])

    tilstand = os.path.join(a.ut, "forrige_kandidater.json")
    forrige = set(json.load(open(tilstand))) if os.path.exists(tilstand) else set()
    kandidater = sorted((r for r in rader if r["varsle"]), key=lambda r: -r["cagr_5aar"])
    tekst = melding(kandidater, forrige, len(rader), len(feil))
    if a.ingen_telegram:
        print(tekst)
    else:
        telegram.send(tekst)
    json.dump([k["ticker"] for k in kandidater], open(tilstand, "w"))
    if selskaper and len(feil) > len(selskaper) / 2:
        sys.exit(f"Over halvparten feilet ({len(feil)} av {len(selskaper)}), sjekk datakildene.")


if __name__ == "__main__":
    main()
