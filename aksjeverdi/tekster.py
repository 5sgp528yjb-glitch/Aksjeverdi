"""Skriver kort selskapsbeskrivelse og kritisk makroanalyse med Claude (med nettsøk), én gang i måneden.

Kjør: python -m aksjeverdi.tekster --data <data.json eller URL> [--tickers IT,ADBE] [--maks-avstand 0.10] [--maks 30]
Krever ANTHROPIC_API_KEY. Lagrer tekster/<TICKER>.json, som nettsiden viser på aksjesiden.
"""
import argparse, json, os, re, sys
from datetime import date

MODELL = "claude-opus-5-5"
MAPPE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tekster")

SYSTEM = """Du er en nøktern, kritisk aksjeanalytiker i tradisjonen etter Benjamin Graham og Warren Buffett.
Leseren er en norsk privatinvestor som ikke er finansekspert, som har mesteparten i indeksfond og bare kjøper
enkeltaksjer når de er klart under egenverdi. Teksten skal være nøktern og kritisk, ikke salgsprat.

Skriv på enkel norsk bokmål, uten fagsjargong (forklar ord som må med). Ingen overskrifter, ingen punktlister,
ingen emoji. Søk på nettet etter ferske nyheter (siste 6 måneder) før du skriver, og bruk bare fakta du har funnet
eller som står i tallene du får. Finnes det ikke noe, skriv det nøytralt, f.eks. «Søket fant ingen ferske nyheter om …».

Skriv objektivt, upersonlig, profesjonelt og analytisk, som i en analytikerrapport, men fortsatt enkelt.
Ingen personlige pronomen: aldri «jeg», «meg», «min», «mitt», «vi», «oss», «vår», «du», «deg», «din», «ditt».
Ingen personlige vendinger som «ærlig», «min konklusjon», «mitt anslag», «jeg tror», «jeg fant», «etter mitt skjønn»
eller «kursen din». Ikke omtal deg selv eller hvem som har skrevet teksten. Bruk formuleringer som
«Beregningen viser …», «Tallene tyder på …», «Analytikere peker på …», «Søket fant …», «Det er usikkert om …»,
«Konklusjonen er …», «Et grovt anslag gir …». Kall modellens tall «beregnet verdi» og «verdien med 20 % margin»
(beregnet verdi minus sikkerhetsmarginen; bruk prosenten som står i tallene). Skill alltid klart mellom kurs, som er
markedsprisen, og verdi, som er beregnet. Bruk aldri ordene «kjøpskurs» eller «kjøp under».

Svar i nøyaktig dette formatet:
BESKRIVELSE:
<2-3 setninger: hva selskapet gjør, hvordan det tjener penger, og hva som eventuelt er konkurransefortrinnet.>
MAKRO:
<3 korte avsnitt: (1) hva som driver eller truer veksten de neste 3-5 årene (marked, konkurranse, teknologi,
regulering, sykluser), (2) hvorfor kursen trolig er lav nå, og om det er midlertidig eller varig,
(3) en nøktern konklusjon: er sikkerhetsmarginen stor nok gitt risikoen, og hva bør leseren følge med på
(konkrete tegn på at caset er brutt).>"""


def _pst(x):
    return "ukjent" if x is None else f"{x:.0%}"


def _kr(x):
    return "ukjent" if x is None else f"{x:.2f}"


def prompt(r):
    i = r.get("innside") or {}
    margin = f"{(1 - r['kjopskurs'] / r['verdi']) * 100:.3g} %" if r.get("kjopskurs") and r.get("verdi") else "20 %"
    periode = f"fra {i['fra']}" if i.get("ufullstendig") and i.get("fra") else "siste 12 mnd"
    return (f"Selskap: {r['navn']} ({r['ticker']}), sektor {r['sektor']}.\n"
            f"Kurs {_kr(r.get('kurs'))} {r.get('kursvaluta', 'USD')}. Beregnet verdi {_kr(r.get('verdi'))}, verdi med {margin} margin {_kr(r.get('kjopskurs'))} "
            f"({r.get('krav', 0.09) * 100:.3g}% avkastningskrav, nivå: {r.get('nivaa') or 'vanlig'}; {margin} sikkerhetsmargin"
            f"{'; verdien bygger på snittet av 5-7 års fri kontantstrøm fordi selskapet er syklisk' if r.get('normalisert') else ''}). "
            f"Kvalitetsaksje: {'ja' if r.get('kvalitet') else 'nei'} ({r.get('antall_ok', '?')} av 6 tester; "
            f"feilet: {', '.join(k['navn'] for k in r.get('kriterier', []) if not k['ok']) or 'ingen'}).\n"
            f"Historisk vekst i fri kontantstrøm per aksje: {_pst(r.get('vekst_hist'))} i året siste 3 år mot de 3 før, "
            + (f"{_pst(r.get('vekst_lang'))} i året over {r['vekst_lang_aar']} år. " if r.get('vekst_lang') is not None and r.get('vekst_lang_aar')
               else "lang vekst kan ikke måles (under 6 år med fri kontantstrøm), så bare de siste 3 årene brukes, med tak på 10 %. ")
            + f"Vekst brukt i beregnet verdi: {_pst(r.get('vekst'))} i året, og {r.get('evig_vekst', 0.03) * 100:.2g}% evig vekst"
            f"{' (' + r['posisjon'] + ' posisjon: ' + r['posisjon_grunn'] + ')' if r.get('posisjon_grunn') else ''}. "
            f"Omsetningsvekst siste 12 måneder: {_pst(r.get('vekst_naa'))}.\n"
            f"ROIC {_pst(r.get('roic'))}, netto gjeld/EBITDA {r.get('netto_gjeld_ebitda')}, "
            f"rentedekning {r.get('rentedekning')}.\n"
            + (f"Innsidehandel {periode}: kjøp {i.get('kjop', 0) / 1e6:.1f} mill. $, "
               f"salg {i.get('salg', 0) / 1e6:.1f} mill. $ (herav etter forhåndsavtalt plan {i.get('salg_plan', 0) / 1e6:.1f}).\n"
               if i else "Innsidehandel: screeneren mangler tall for dette selskapet; bør kontrolleres.\n")
            + f"Advarsler fra screeneren: {'; '.join(r.get('advarsler') or []) or 'ingen'}.\n\n"
            "Skriv beskrivelse og makroanalyse.")


def del_opp(tekst):
    b, _, m = tekst.partition("MAKRO:")
    b = b.split("BESKRIVELSE:", 1)[-1].strip()
    return b, m.strip()


PERSONLIG = re.compile(r"\b(jeg|meg|min|mitt|mine|vi|oss|vår|vårt|våre|du|deg|din|ditt|dine|ærlig\w*)\b", re.I)


def personlige_ord(tekst):
    """Personlige pronomen og vendinger som ikke hører hjemme i en objektiv analyse."""
    return sorted({m.group(0).lower() for m in PERSONLIG.finditer(tekst)})


def skriv(client, r):
    messages = [{"role": "user", "content": prompt(r)}]
    tools = [{"type": "web_search_20260318", "name": "web_search", "max_uses": 5}]
    kw = dict(model=MODELL, max_tokens=16000, system=SYSTEM, tools=tools,
              output_config={"effort": "medium"},
              betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    svar = client.beta.messages.create(messages=messages, **kw)
    for _ in range(5):   # nettsøk kan pause turen; send svaret tilbake så fortsetter serveren
        if svar.stop_reason != "pause_turn":
            break
        messages.append({"role": "assistant", "content": svar.content})
        svar = client.beta.messages.create(messages=messages, **kw)
    if svar.stop_reason == "refusal":
        raise RuntimeError("modellen avslo forespørselen")
    tekst = "".join(b.text for b in svar.content if b.type == "text")
    ord_ = personlige_ord(tekst)
    if ord_:   # én omskriving uten nye søk: samme fakta, upersonlig form
        messages += [{"role": "assistant", "content": svar.content},
                     {"role": "user", "content": "Teksten inneholder personlige ord (" + ", ".join(ord_) + "). "
                      "Skriv hele svaret på nytt i samme format med samme fakta, men objektivt og upersonlig, "
                      "uten personlige pronomen eller vendinger. Ikke søk på nytt."}]
        svar = client.beta.messages.create(messages=messages, **kw)
        if svar.stop_reason == "refusal":
            raise RuntimeError("modellen avslo forespørselen")
        tekst = "".join(b.text for b in svar.content if b.type == "text")
    beskrivelse, makro = del_opp(tekst)
    if not beskrivelse or not makro:
        raise RuntimeError("uventet svarformat")
    return {"ticker": r["ticker"], "beskrivelse": beskrivelse, "makro": makro,
            "oppdatert": date.today().strftime("%d.%m.%Y"), "kurs_da": r.get("kurs"), "modell": MODELL}


def les(kilde):
    if kilde.startswith("http"):
        import time
        from .http import hent
        skille = "&" if "?" in kilde else "?"   # forbi hurtigbufferen til GitHub Pages
        return json.loads(hent(f"{kilde}{skille}v={int(time.time())}"))
    with open(kilde, encoding="utf-8") as f:
        return json.load(f)


def velg(data, tickers=None, maks_avstand=0.0, maks=30):
    """Hvilke aksjer som får tekst. Høyst `maks`, de lengst under verdien med margin først (kostnadstak)."""
    if tickers:   # valgfrie aksjer: alle selskaper i screeneren, også de som ikke er kvalitetsaksjer
        valgt = {t.strip().upper() for t in tickers.split(",")}
        rader = [r for r in data["selskaper"] if r["ticker"] in valgt]
    else:
        # Bare S&P 500. Andre selskaper får bare tekst når de bestilles, så den månedlige kostnaden ikke øker. Indeksselskaper
        # med hovedkontor i Europa har land, men er med. I data fra før indeksene ble merket, er S&P 500 selskapene uten land.
        i_sp500 = ((lambda r: "S&P 500" in (r.get("indekser") or [])) if "indekser" in data else (lambda r: not r.get("land")))
        rader = [r for r in data["selskaper"] if r.get("kvalitet") and r.get("kjopskurs") and i_sp500(r)
                 and r.get("avstand") is not None and r["avstand"] <= maks_avstand]
        rader.sort(key=lambda r: r["avstand"])
    return rader[:maks]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", default=os.environ.get("FORRIGE_DATA"), required=False)
    ap.add_argument("--tickers")
    ap.add_argument("--maks-avstand", type=float, default=0.0,
                    help="ta med kvalitetsaksjer under eller inntil så mye over verdien med sikkerhetsmargin (standard 0 = bare under)")
    ap.add_argument("--maks", type=int, default=30,
                    help="høyst så mange aksjer per kjøring, de lengst under verdien med sikkerhetsmargin først (standard 30)")
    a = ap.parse_args(argv)
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ANTHROPIC_API_KEY mangler. Hopper over tekstene.", file=sys.stderr)
        return
    import anthropic
    client = anthropic.Anthropic()
    data = les(a.data)
    rader = velg(data, a.tickers, a.maks_avstand, a.maks)
    os.makedirs(MAPPE, exist_ok=True)
    feil = 0
    for i, r in enumerate(rader, 1):
        try:
            t = skriv(client, r)
            with open(os.path.join(MAPPE, f"{r['ticker']}.json"), "w", encoding="utf-8") as f:
                json.dump(t, f, ensure_ascii=False, indent=1)
            print(f"[{i}/{len(rader)}] {r['ticker']}: ok", file=sys.stderr)
        except Exception as e:
            feil += 1
            print(f"[{i}/{len(rader)}] {r['ticker']}: {e}", file=sys.stderr)
    if rader and feil == len(rader):
        sys.exit("Alle feilet. Sjekk API-nøkkelen og kreditten.")


if __name__ == "__main__":
    main()
