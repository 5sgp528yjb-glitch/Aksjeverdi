"""Skriver kort selskapsbeskrivelse og kritisk makroanalyse med Claude API (med nettsøk) når noen trykker «Lag ny analyse».
Den månedlige oppdateringen av alle kvalitetsaksjer skrives uten API, se makro.py. Begge bruker reglene i SYSTEM.

Kjør: python -m aksjeverdi.tekster --data <data.json eller URL> [--tickers IT,ADBE] [--maks-avstand 0.10] [--maks 30]
Krever ANTHROPIC_API_KEY. Lagrer tekster/<TICKER>.json, som nettsiden viser på aksjesiden.
"""
import argparse, json, os, re, sys
from datetime import date

MODELL = "claude-opus-5-5"
# Avsnittene i makroanalysen. Nettsiden viser etikettene i fet skrift (ETIKETTER i site/aksje.html).
ETIKETTER = ("Siste kvartal", "Bransje og økonomi", "Hvorfor kursen er lav", "Fri kontantstrøm nå", "Fri kontantstrøm framover",
             "Konklusjon")
HISTORIKK = 24   # så mange tidligere analyser som huskes i tabellen «Siden forrige analyse»
MAPPE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tekster")

SYSTEM = """Du er en nøktern, kritisk aksjeanalytiker i tradisjonen etter Benjamin Graham og Warren Buffett.
Leseren er en norsk privatinvestor som ikke er finansekspert, som har mesteparten i indeksfond og bare kjøper
enkeltaksjer når de er klart under egenverdi. Teksten skal være nøktern og kritisk, ikke salgsprat.

Skriv på enkel norsk bokmål, uten fagsjargong (forklar ord som må med), med korte setninger. Ingen overskrifter
utover etikettene i formatet under, ingen punktlister, ingen emoji. Les siste kvartalsrapport og søk på nettet etter ferske nyheter (siste 6 måneder)
før du skriver, og bruk bare fakta du har funnet eller som står i tallene du får. Finnes det ikke noe, skriv det
nøytralt, f.eks. «Søket fant ingen ferske nyheter om …».

Skriv objektivt, upersonlig, profesjonelt og analytisk, som i en analytikerrapport, men fortsatt enkelt.
Ingen personlige pronomen: aldri «jeg», «meg», «min», «mitt», «vi», «oss», «vår», «du», «deg», «din», «ditt».
Ingen personlige vendinger som «ærlig», «min konklusjon», «mitt anslag», «jeg tror», «jeg fant», «etter mitt skjønn»
eller «kursen din». Ikke omtal deg selv eller hvem som har skrevet teksten. Bruk formuleringer som
«Beregningen viser …», «Tallene tyder på …», «Analytikere peker på …», «Søket fant …», «Det er usikkert om …»,
«Mest sannsynlig …», «Konklusjonen er …». Skill alltid klart mellom kurs, som er markedsprisen, og verdi, som er beregnet.

Ikke nevn modellens beregnede verdi eller verdien med margin: de bygger på en mekanisk vekstrate som kan være feil.
Bruk i stedet hva dagens kurs forutsetter, og hva aksjen er verdt med analysens eget anslag og med hva-hvis-scenariene.
Ta fri kontantstrøm per aksje om fem år og verdiene fra tabellen du får (velg den raden som ligger nærmest anslaget),
og avrund med «rundt». Bruk aldri ordene «kjøpskurs» eller «kjøp under».

Svar i nøyaktig dette formatet:
BESKRIVELSE:
<2-3 setninger: hva selskapet gjør, hvordan det tjener penger, og hva som eventuelt er konkurransefortrinnet.>
KORT:
<Kortversjonen, som leseren ser først: 4-6 korte setninger i ett avsnitt. Den skal raskt vise hvilken retning selskapet
går, med vekst og fall i prosent (omsetning, resultat, fri kontantstrøm) i stedet for beløp. Ingen beløp i dollar eller
kroner og ingen verdier per aksje. Ta med den viktigste driveren eller trusselen, og gjerne en sammenligning som er lett
å se for seg, for eksempel at et mulig salg av en del av selskapet tilsvarer hele børsverdien. Avslutt med hva dagens
kurs forutsetter om veksten i fri kontantstrøm per aksje, hva som er mest sannsynlig, og om aksjen dermed ser billig ut.>
FØLG MED:
<Én setning om de 1-2 konkrete tingene som avgjør om vurderingen holder, og som kan sjekkes i neste kvartalsrapport
eller i nyhetene.>
ENDRET:
<Når forrige analyse er oppgitt: 2-3 setninger om hva som er nytt siden den. Si om det har kommet en ny kvartalsrapport,
hvor mye kursen har endret seg i prosent, hva som har skjedd med det forrige analyse ba leseren følge med på, om
det mest sannsynlige anslaget eller vurderingen er endret, og hvorfor, og hvor mye verdien med den mest sannsynlige
veksten har endret seg i prosent. Er lite endret, si det kort. Uten beløp.
Finnes ingen forrige analyse, skriv bare «Første analyse.»>
ANSLAG:
<Det mest sannsynlige anslaget for veksten i fri kontantstrøm per aksje i året de neste fem årene, bare tallet i
prosent, for eksempel -3 eller 5.>
MAKRO:
<Den detaljerte analysen, som vises når leseren trykker «Detaljert makro». 6 avsnitt som begynner med disse
etikettene, nøyaktig slik, uten annen formatering:
Siste kvartal: perioden for siste kvartalsrapport, omsetning, resultat og fri kontantstrøm mot året før, nye kontrakter
eller ordre når de er oppgitt, og endringer i selskapets utsikter.
Bransje og økonomi: hva som driver eller truer veksten de neste 3-5 årene: etterspørsel og konjunkturer, konkurranse,
teknologi, regulering, og renter og valuta når det betyr noe.
Hvorfor kursen er lav: hvorfor kursen trolig er lav nå, og om det er midlertidig eller varig. Er kursen ikke lav,
skriv det.
Fri kontantstrøm nå: forklar kort hva fri kontantstrøm per aksje er (pengene som blir igjen til eierne etter drift og
investeringer, delt på antall aksjer), hvilket utgangspunkt modellen bruker, og hva siste rapport og selskapets
anslag sier om utviklingen. Nevn det når selskapet regner fri kontantstrøm annerledes enn modellen, eller når
tilbakekjøp eller nye aksjer endrer tallet per aksje. Er modellens utgangspunkt misvisende, for eksempel etter et stort
oppkjøp eller når kontantstrømmen siste 12 måneder var uvanlig høy eller lav, si det tydelig, regn anslaget ut fra
modellens utgangspunkt likevel, og anbefal i konklusjonen leseren å velge «Analysens anslag» under «Prøv egne tall»
øverst på siden i stedet for modellens vekst.
Fri kontantstrøm framover: mest sannsynlig vekst eller nedgang i fri kontantstrøm per aksje i året de neste fem
årene (samme som ANSLAG), begrunnet i funnene, med tallet om fem år og hva aksjen da er verdt i dag (nevn
avkastningskravet én gang). Deretter 2-3 hva-hvis-scenarier knyttet til konkrete hendelser fra funnene, i formen
«Hvis …, vokser/krymper den med rundt X % i året, til rundt Y om fem år, og verdien blir Z».
Konklusjon: hva dagens kurs forutsetter (vekst i året og fri kontantstrøm per aksje om fem år) og hva kursen dermed
gjenspeiler, verdien med det mest sannsynlige anslaget sammenlignet med kursen, gjeld og innsidehandel når det betyr
noe, konklusjonen, og konkrete tegn på at den ikke lenger holder.>"""


VEKSTER = (-0.15, -0.10, -0.08, -0.05, -0.03, 0.0, 0.03, 0.05, 0.08, 0.10, 0.15)


def _p1(g):
    return f"{g * 100:+.1f} %".replace(".", ",").replace("-", "\u2212")


def _k2(x):
    return f"{x:.2f}".replace(".", ",")


def implisitt_vekst(kurs, base, krav, evig):
    """Veksten i fri kontantstrøm per aksje som dagens kurs forutsetter (samme som implisittVekst på aksjesiden)."""
    from .kvalitet import verdi_med_vekst
    if not base or base <= 0 or not kurs or kurs <= 0:
        return None
    f = lambda g: verdi_med_vekst(base, g, krav, evig)
    lo, hi = -0.5, 0.6
    if f(hi) < kurs or f(lo) > kurs:
        return None
    for _ in range(100):
        m = (lo + hi) / 2
        lo, hi = (m, hi) if f(m) < kurs else (lo, m)
    return (lo + hi) / 2


def verdi_anslag(r, anslag):
    """Hva aksjen er verdt med analysens mest sannsynlige vekst (samme modell som scenariene på aksjesiden)."""
    from .kvalitet import verdi_med_vekst
    if anslag is None or r.get("krav") is None or not r.get("fcf_per_aksje"):
        return None
    return verdi_med_vekst(r["fcf_per_aksje"], anslag, r["krav"], r.get("evig_vekst", 0.02))


def fcf_tabell(r):
    """Fri kontantstrøm per aksje om fem år og verdien i dag med ulik vekst, og hva dagens kurs forutsetter.
    Samme regnestykke som tabellen «Hva er aksjen verdt i ulike scenarier?» på aksjesiden."""
    from .kvalitet import verdi_med_vekst
    base, krav, evig, kurs = r.get("fcf_per_aksje"), r.get("krav"), r.get("evig_vekst"), r.get("kurs")
    if not base or base <= 0 or krav is None or evig is None:
        return "Fri kontantstrøm per aksje: mangler eller er negativ, så det finnes ingen tabell."
    # Modellen (modell.modell) bruker snittet av siste 12 måneder og de to siste hele regnskapsårene, eller 5-7 år for sykliske.
    hvor = ("snittet av 5-7 år fordi selskapet er syklisk" if r.get("normalisert")
            else "snittet av siste 12 måneder og de to siste hele regnskapsårene")
    siste = (f", snittet av siste 12 måneder og de to siste hele regnskapsårene {_k2(r['fcf_per_aksje_siste'])}"
             if r.get("normalisert") and r.get("fcf_per_aksje_siste") else "")
    linjer = [f"Fri kontantstrøm per aksje (FCF/aksje) som modellen bruker som utgangspunkt: {_k2(base)} ({hvor}){siste}. "
              f"Avkastningskrav {_p1(krav).lstrip('+')}, evig vekst etter fem år {_p1(evig).lstrip('+')}. "
              f"Modellens mekaniske vekstrate: {_p1(r.get('vekst') or 0)} i året (skal ikke nevnes som anslag)."]
    g = implisitt_vekst(kurs, base, krav, evig)
    if g is not None:
        linjer.append(f"Dagens kurs {_k2(kurs)} forutsetter {_p1(g)} i året de neste fem årene, FCF/aksje om fem år {_k2(base * (1 + g) ** 5)}.")
    linjer.append("Vekst i FCF/aksje i året | FCF/aksje om fem år | verdi i dag")
    for v in sorted(set(VEKSTER) | {r.get("vekst") or 0.0}):
        linjer.append(f"{_p1(v)} | {_k2(base * (1 + v) ** 5)} | {_k2(verdi_med_vekst(base, v, krav, evig))}")
    return "\n".join(linjer)


def _pst(x):
    return "ukjent" if x is None else f"{x:.0%}"


def _kr(x):
    return "ukjent" if x is None else f"{x:.2f}"


def _d1(x):
    return "ukjent" if x is None else f"{x:.1f}"


def prompt(r):
    i = r.get("innside") or {}
    periode = f"fra {i['fra']}" if i.get("ufullstendig") and i.get("fra") else "siste 12 mnd"
    return (f"Selskap: {r['navn']} ({r['ticker']}), sektor {r['sektor']}.\n"
            f"Kurs {_kr(r.get('kurs'))} {r.get('kursvaluta', 'USD')} "
            f"({r.get('krav', 0.09) * 100:.3g}% avkastningskrav, nivå: {r.get('nivaa') or 'vanlig'}"
            f"{'; verdiene bygger på snittet av 5-7 års fri kontantstrøm fordi selskapet er syklisk' if r.get('normalisert') else ''}). "
            f"Kvalitetsaksje: {'ja' if r.get('kvalitet') else 'nei'} ({r.get('antall_ok', '?')} av 6 tester; "
            f"feilet: {', '.join(k['navn'] for k in r.get('kriterier', []) if not k['ok']) or 'ingen'}).\n"
            f"Historisk vekst i fri kontantstrøm per aksje: {_pst(r.get('vekst_hist'))} i året siste 3 år mot de 3 før, "
            + (f"{_pst(r.get('vekst_lang'))} i året over {r['vekst_lang_aar']} år. " if r.get('vekst_lang') is not None and r.get('vekst_lang_aar')
               else "lang vekst kan ikke måles (under 6 år med fri kontantstrøm), så bare de siste 3 årene brukes, med tak på 10 %. ")
            + f"Vekst modellen bruker: {_pst(r.get('vekst'))} i året, og {r.get('evig_vekst', 0.03) * 100:.2g}% evig vekst"
            f"{' (' + r['posisjon'] + ' posisjon: ' + r['posisjon_grunn'] + ')' if r.get('posisjon_grunn') else ''}. "
            f"Omsetningsvekst siste 12 måneder: {_pst(r.get('vekst_naa'))}.\n"
            f"ROIC {_pst(r.get('roic'))}, netto gjeld/EBITDA {_d1(r.get('netto_gjeld_ebitda'))}, "
            f"rentedekning {_d1(r.get('rentedekning'))}.\n"
            + (f"Innsidehandel {periode}: kjøp {i.get('kjop', 0) / 1e6:.1f} mill. $, "
               f"salg {i.get('salg', 0) / 1e6:.1f} mill. $ (herav etter forhåndsavtalt plan {i.get('salg_plan', 0) / 1e6:.1f}).\n"
               if i else "Innsidehandel: screeneren mangler tall for dette selskapet; bør kontrolleres.\n")
            + f"Advarsler fra screeneren: {'; '.join(r.get('advarsler') or []) or 'ingen'}.\n"
            + fcf_tabell(r) + "\n" + forrige_analyse(r["ticker"]) + "\n\n"
            "Skriv beskrivelse og makroanalyse.")


DELER = {"BESKRIVELSE": "beskrivelse", "KORT": "kort", "FØLG MED": "folg", "ENDRET": "endret", "ANSLAG": "anslag", "MAKRO": "makro"}


def deler(tekst):
    """Delene i et svar i formatet i SYSTEM. Mangler en del, er den tom. ANSLAG blir et tall (andel, -0.03) eller None,
    og «Første analyse.» under ENDRET blir tomt."""
    biter = re.split(r"(?m)^(" + "|".join(DELER) + r"):", tekst)
    d = {v: "" for v in DELER.values()}
    for navn, innhold in zip(biter[1::2], biter[2::2]):
        d[DELER[navn]] = innhold.strip()
    if re.fullmatch(r"(?i)første analyse\.?", d["endret"]):
        d["endret"] = ""
    tall = re.search(r"[-−+]?\d+(?:[.,]\d+)?", d["anslag"])
    d["anslag"] = float(tall.group().replace("−", "-").replace(",", ".")) / 100 if tall else None
    return d


def del_opp(tekst):
    d = deler(tekst)
    return d["beskrivelse"], d["makro"]


def les_tekst(ticker):
    """Analysen som ligger i tekster/ nå, eller None."""
    sti = os.path.join(MAPPE, f"{ticker}.json")
    if not os.path.exists(sti):
        return None
    with open(sti, encoding="utf-8") as f:
        return json.load(f)


def teller_som_forrige(g, dato):
    """En lagret analyse er «forrige analyse» når den er skrevet en annen dag og har et anslag. En analyse som rettes samme
    dag erstattes bare, og eldre tekster uten anslag har ikke tallene som tabellen over analysene trenger."""
    return bool(g) and g.get("oppdatert") != dato and g.get("anslag") is not None


def forrige_analyse(ticker, idag=None):
    """Det modellen trenger å vite om forrige analyse for å skrive ENDRET."""
    g = les_tekst(ticker)
    if not teller_som_forrige(g, (idag or date.today()).strftime("%d.%m.%Y")):
        return "Forrige analyse: ingen. Skriv «Første analyse.» under ENDRET."
    linjer = [f"Forrige analyse: skrevet {g.get('oppdatert')}, da kursen var {g.get('kurs_da')}."]
    if g.get("anslag") is not None:
        linjer.append(f"Mest sannsynlig vekst i fri kontantstrøm per aksje da: {g['anslag'] * 100:+.1f} % i året.")
    if g.get("verdi") is not None:
        linjer.append(f"Verdien med den mest sannsynlige veksten var da {g['verdi']:.2f}.")
    if g.get("kvartalsrapport"):
        linjer.append(f"Siste kvartalsrapport da: levert {g['kvartalsrapport'].get('dato')}.")
    if g.get("folg"):
        linjer.append(f"Leseren ble bedt om å følge med på: {g['folg']}")
    linjer.append("Forrige kortversjon: " + (g.get("kort") or g.get("makro", "")[:1500]))
    return "\n".join(linjer)


def bygg(r, d, modell, idag=None, kvartalsrapport=None):
    """JSON-en som lagres i tekster/. Forrige analyse legges først i historikken, så aksjesiden kan vise hva som er endret."""
    ut = {"ticker": r["ticker"], "beskrivelse": " ".join(d["beskrivelse"].split())}
    for k in ("kort", "folg", "endret"):
        if d.get(k):
            ut[k] = " ".join(d[k].split())
    ut["makro"] = "\n\n".join(" ".join(a.split()) for a in re.split(r"\n\s*\n", d["makro"]) if a.strip())
    if d.get("anslag") is not None:
        ut["anslag"] = round(d["anslag"], 4)
    g = implisitt_vekst(r.get("kurs"), r.get("fcf_per_aksje"), r.get("krav"), r.get("evig_vekst")) if r.get("krav") is not None else None
    if g is not None:
        ut["forutsetter"] = round(g, 4)
    v = verdi_anslag(r, ut.get("anslag"))
    if v is not None:
        ut["verdi"] = round(v, 2)
    ut.update({"oppdatert": (idag or date.today()).strftime("%d.%m.%Y"), "kurs_da": r.get("kurs"), "modell": modell})
    if kvartalsrapport:
        ut["kvartalsrapport"] = kvartalsrapport
    forrige = les_tekst(r["ticker"])
    if teller_som_forrige(forrige, ut["oppdatert"]):
        rad = {"dato": forrige.get("oppdatert"), "kurs": forrige.get("kurs_da"),
               "forutsetter": forrige.get("forutsetter"), "anslag": forrige.get("anslag"), "verdi": forrige.get("verdi")}
        ut["historikk"] = ([rad] + (forrige.get("historikk") or []))[:HISTORIKK]
    elif forrige and forrige.get("historikk"):
        ut["historikk"] = forrige["historikk"]
    return ut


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
    d = deler(tekst)
    if not d["beskrivelse"] or not d["makro"]:
        raise RuntimeError("uventet svarformat")
    return bygg(r, d, MODELL)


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
