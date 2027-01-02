# Aksjeverdi

Prosjekt, Verdivurdering av aksjer, 5 års sparehorisont. Mål: Bedre avkastning enn bankens rente.

## Screener for kvalitetsaksjer (nettside)

**Nettside:** https://5sgp528yjb-glitch.github.io/Aksjeverdi/

Programmet leter gjennom hele S&P 500, andre amerikanske selskaper med over 1 mrd. dollar i fri flyt, kanadiske og europeiske selskaper som
rapporterer til SEC og et utvalg selskaper på Oslo Børs, finner kvalitetsselskaper, regner ut verdien og verdien med 20 % margin (verdien minus 20 %). Settes Telegram opp (valgfritt), kommer det et varsel når en kvalitetsaksje faller under verdien med 20 % margin.

| Når | Hva skjer |
|---|---|
| Lørdag kl. 07 | Alle regnskap leses på nytt fra SEC. Nye kvartalsrapporter gir ny beregnet verdi. |
| Hverdager kl. 23:30 | Nye kurser for alle selskapene. |
| Den 1. i måneden | Månedens kjøpsplan på Telegram, hvis det er satt opp. |
| Hver måned | Claude oppdaterer makroanalysen for alle kvalitetsaksjene, billigste først, med siste kvartalsrapport. Kjøres som en planlagt oppgave i Claude Code og bruker ikke API-et, så det koster ingenting ekstra (se «Makroanalysen» under). |

Tidene er norsk vintertid, og GitHub kan starte jobbene noe senere. Om sommeren blir det én time senere på klokken.

**Hvis noe svikter:** Feiler over 25 % av selskapene, publiseres ingenting, og siden beholder forrige resultat. Feiler
enkeltselskaper, beholdes de forrige tallene med en advarsel. Er kursene over 4 døgn eller regnskapene over 9 døgn gamle,
vises en advarsel øverst på siden. GitHub slår av tidsplaner etter 60 dager uten aktivitet i repoet, så hver
planlagte kjøring slår dem på igjen.

**Reglene** (aksjeverdi/kvalitet.py og modell.py, de samme som i backtesten, variant G):
1. Kvalitet, alle seks må være oppfylt: ROIC (median 5 år) minst 12 %, driftsoverskudd hvert av de siste
   5 årene, positiv fri kontantstrøm (høyst ett svakt år), voksende fri kontantstrøm per aksje,
   netto gjeld under 3 års fri kontantstrøm og aksjeantall som øker maks 2 % i året.
   All rentebærende gjeld i årsrapportens balanse telles, minus 65 % av utlån til kunder (aksjeverdi/xbrl_gjeld.py).
2. Verdi: fri kontantstrøm per aksje etter aksjebonuser («owner earnings»), som utgangspunkt snittet av siste 12 måneder og de
   to siste hele regnskapsårene, den laveste av historisk normalisert vekst og
   omsetningsvekst siste 12 måneder (0–15 %) i 5 år, deretter gradvis mot evig vekst. Avkastningskravet er 8,5 % for svært
   trygge selskaper, 9 % for vanlige, 11 % for gjeldstunge og 12 % for sykliske. Sykliske selskaper verdsettes på snittet
   av 5–7 års fri kontantstrøm per aksje.
   Historisk vekst måles over 6 år (siste 3 mot de 3 før) og inntil 10 år. Historisk normalisert vekst demper kortvarige hopp: er den korte høyest, brukes middelverdien;
   har omsetningen hoppet over 30 % på ett år (ofte oppkjøp), brukes bare den lange.
   Evig vekst er 2 % ved svak posisjon (under 2 % årlig omsetningsvekst over 5 år, eller over 2 prosentpoeng fall i
   driftsmarginen), 3,2 % ved sterk (minst 5 % omsetningsvekst, ROIC minst 20 % i 80 % av årene, stabil margin og ikke
   fallende omsetning siste 12 måneder), ellers 3 %.
3. Verdi, 20 % margin = beregnet verdi minus 20 % sikkerhetsmargin. Grahams tall vises som sammenligning.

**Kontroll av tallene** (aksjeverdi/sec_inputs.py): Aksjeantall i tusen eller millioner rettes mot resultatet per aksje. Utskillelser som Yahoo fører som
splitt, tas bort når aksjeantallet i rapportene ikke endret seg. Har et selskap sluttet å bruke en merkelapp, brukes ikke det gamle tallet. Er investeringene ført
med en uvanlig merkelapp, hentes de derfra (den største, når det er flere: oljeselskaper som Permian Resources fører utbyggingen av feltene for seg),
og finnes ingen, brukes avskrivningene. Aksjeantall under en tidel av dagens er fra før børsnoteringen (Hayward) og brukes ikke. Utstyr og biler som kjøpes for å leies ut (Caterpillar, PACCAR, Deere, General Motors) regnes som investering,
og salg av brukt utstyr trekkes ikke fra. CNH og United Rentals fører dette med egne merkelapper, som leses fra rapportene i `aksjeverdi/egne_merkelapper.py`. Bare sammenhengende regnskapsår teller. Er kontantstrømmen eller egenkapitalen
per aksje over 50 ganger kursen, tas selskapet ut.

**Europeiske selskaper** står i `aksjeverdi/europa.csv` med land, bransje og hvor mange vanlige aksjer én ADR tilsvarer. Listen er laget
fra SECs registre i desember 2026 og oppdateres ikke av seg selv: nye selskaper legges til som en ny rad, og `aksjer_per_adr` og `adr_dato`
hentes fra forsiden av siste årsrapport. `aksjeverdi/utland.py` oversetter IFRS-regnskap til samme form som de amerikanske, regner om til
dollar og ADR, og trekker leie og renter fra kontantstrømmen. Er de kvalitetsaksjer, får de månedlig makroanalyse som de andre.
Selskaper i S&P 500 som også står i listen (f.eks. Accenture og Medtronic), verdsettes som amerikanske selskaper, men får landet herfra
(`screener.merk_indekser`).

**Kanadiske selskaper** står i `aksjeverdi/kanada.csv`, på samme form som europa.csv, og regnes på samme måte. Alle kanadiske selskaper med aksjer på
NYSE eller Nasdaq som har levert årsrapport til SEC (10-K, 40-F eller 20-F) siste 18 måneder, er med, utenom banker og forsikring. De handles med de samme
aksjene i USA og Canada, så `aksjer_per_adr` er 1. Lululemon står der bare for å få landet sitt, den er med i S&P 500.

**Andre amerikanske selskaper** står i `aksjeverdi/usa.csv`: selskaper utenfor S&P 500 med over 1 mrd. dollar i fri flyt (oppgitt på forsiden av
årsrapporten), utenom banker, forsikring og andre finansselskaper. Sektor og bransje er fra Yahoo. Listene for Canada og USA ble laget fra SECs
registre i desember 2026 og bør lages på nytt omtrent én gang i året. Fabrinet og Genpact er med selv om adressen hos SEC er utenfor USA, fordi
de er i S&P 400. Helseforsikring (Molina, Oscar) er med, fordi GICS regner det som helse. For selskapene i S&P 400 brukes sektor og bransje
fra GICS (S&P 400-tabellen på Wikipedia), som for S&P 500. Da regnes betalingsselskaper som WEX og Shift4 som finans og tas ut, slik Visa og
PayPal er. MercadoLibre er ikke med: kontantstrømmen inneholder innskudd og utlån i betalingstjenesten, og verdien ble fire ganger kursen.
Avis Budget, Clearway, Hess Midstream og Plains GP står i `UTELATT` i `aksjeverdi/universe.py` med grunnen som vises på siden: bilkjøpene
er ikke med i investeringene, eller aksjene på børsen eier bare en del av virksomheten som regnskapet viser.

**Indekser:** Landvalget på nettsiden har også indeksene S&P 500, Nasdaq-100, Dow Jones, S&P 400, S&P/TSX 60 og OBX (`aksjeverdi/indekser.py`).
Hvert selskap har indeksene sine i `indekser` i data.json. S&P 500 er samme liste som screeneren bruker, de fire neste hentes fra Wikipedia hver
lørdag, og feiler det, brukes forrige ukes medlemmer. Flyttes en tabell til en egen listeside på Wikipedia, slik Dow Jones og Nasdaq-100 ble i 2026, følger
kjøringen lenken dit og ber om at sidenavnet i `WIKI` oppdateres. Kjøringen skriver ut hvor mange i hver indeks som er med, og hvilke som mangler. Banker og
forsikring mangler med vilje. Står det andre der, bør `usa.csv` eller `kanada.csv` utvides. OBX står fast i `indekser.py` (Euronext gir ikke ut
hele listen gratis) og må oppdateres etter revisjonene i mars og september. Kjøringen minner om det når neste revisjon har trådt i kraft.
Kursvarsel på Telegram sendes ikke for selskaper som er nye i screeneren, bare for dem som har falt under verdien med margin.

**Selskaper uten SEC-rapport** (Umicore `UMI.BR` og Fugro `FUR.AS`) står i `aksjeverdi/egne_regnskap.json` med tall ført inn for hånd, i millioner
euro. Kursen hentes automatisk fra hjemmebørsen. Etter hvert halvår og helår må tallene oppdateres: legg nytt helår først i listene og bytt `siste12`.
Er tallene over 9 måneder gamle, kommer det en advarsel på aksjen, og etter 18 måneder tas den ut.

**Norske selskaper** står i `aksjeverdi/norge.csv`. Teksten i `utelatt` er grunnen til at et selskap ikke får beregnet verdi, og den vises på siden. Teksten i
`advarsel` vises på aksjesiden. Regnskapene hentes fra årsrapportene i det europeiske formatet ESEF på NewsWeb (Oslo Børs) og ligger i
`aksjeverdi/norge_regnskap.csv`. Tall som bare står i notene, f.eks. leie, er ført inn for hånd i `aksjeverdi/norge_noter.csv` med kilde, og de går foran.
Kjør `python -m aksjeverdi.norge` i mai hvert år, når årsrapportene er levert. Den henter bare nye rapporter og skriver ut linjer som ikke summerer riktig,
år der virksomhet er solgt eller omsetningen er regnet om, notetall som mangler, og avvik fra Yahoo. Alt må forklares eller rettes før filene legges inn.
Store hendelser etter årsskiftet, som nye aksjer, fusjoner og salg, er ikke med i tallene. De må skrives inn i `advarsel` eller `utelatt` for hånd ut fra
børsmeldingene på NewsWeb. `python -m aksjeverdi.norge --meldinger 2026-12-26` viser meldinger fra en dato med slike ord i tittelen, og hvor mye
aksjeantallet har endret seg mot tallet modellen bruker. `--melding ID` viser teksten i én melding. Det sjekkes hver måned, og ble sist gjort 26. desember 2026.
Kurs og verdi er i kroner. Equinor og Frontline hentes fra SEC.
ROIC regnes med skattekostnaden i regnskapet for oljeselskaper på norsk sokkel (Equinor, Aker BP, Vår Energi og DNO), fordi de betaler 78 % skatt. Alle andre regnes med 21 %.

Banker og forsikring er utelatt (fri kontantstrøm passer ikke for dem).

**5 år og 10 år:** To hovedfaner øverst på begge sidene velger hvor lenge veksten varer i beregnet verdi. «5 år» er modellen over, som er backtestet.
«10 år» er en speiling av den: samme vekst, avkastningskrav og evig vekst, men veksten varer i 10 år og går gradvis mot evig vekst i år 11–15.
Listene, nøkkeltallene, egne vekstanslag og aksjesiden (verdi og kurs om 10 år, scenarier og avkastning per år) følger valget, som står i adressen (`?aar=10`).
Verdien med 10 år regnes i nettleseren (`site/egne.js` og `site/aksje.html`, fanene i `site/periode.js`) og med `kvalitet.verdi_med_vekst(..., aar=10)`,
som screeneren bruker til merket «Ny» i listen under verdi. Varslene, kjøpsplanen på Telegram og analysetekstene følger fortsatt 5 år. «10 år» er ikke backtestet.

**Temaer:** Leseren velger tema øverst på siden, og valget lagres i nettleseren. Et nytt tema er en ny fil `site/tema-<id>.css` og en linje i `site/tema.js`.

**Egne vekstanslag:** «Lagre vekstanslag» under grafen med fri kontantstrøm, øverst på aksjesiden, lagrer veksten (og avkastningskravet, hvis det er endret) i nettleseren,
og knappen blir «Oppdater vekstanslag». Aksjen havner i fanen «Egne vekstanslag» på forsiden, der verdien regnes med de nyeste tallene og leserens vekst,
og der aksjer kan fjernes eller søkes opp. Neste gang aksjesiden åpnes, står «Ditt vekstanslag» øverst i listen over vekst og er valgt.
I «Hva er aksjen verdt i ulike scenarier?» på aksjesiden står anslaget som en egen rad med gull stripe og merket «Ditt vekstanslag» med blinken,
sortert etter verdi i dag som de andre radene, og med avkastningskravet som ble lagret. Er veksten og kravet de samme som i en av radene, får den
raden merket i stedet. Raden kommer med en gang anslaget lagres eller oppdateres.
I de andre listene er raden uthevet, med leserens verdi under modellens, merket med en blink, og raden som åpnes ved trykk viser anslaget.
Anslagene ligger bare i nettleseren (`site/egne.js`), så andre som besøker siden, ser dem ikke, og mobil og PC har hver sin liste.

**Selskap følges:** «Følg selskapet» rett under «Lagre vekstanslag» på aksjesiden, ved glidebryteren for veksten, og søket i fanen «Selskap følges» på forsiden
legger selskapet i fanen. Leseren kan følge høyst 6 selskaper, og «5 år» og «10 år» har hver sin liste. Fanen står først og åpnes når forsiden lastes, hvis leseren
følger minst ett selskap i hovedfanen som er valgt, ellers åpnes «Kvalitetsaksjer». I fanen står selskapene på en radar og som kort, billigst først. Radaren
er snudd: langt ute er kursen lav mot beregnet verdi, og nær midten er den høy, som en fare som nærmer seg. Ingen står nærmere midten enn 1/8 av radien.
Ekkoene er oransje, og en grønn ring rundt betyr at kursen er under verdien, en rød at den er over: leserens verdi fra egne vekstanslag når den finnes,
ellers beregnet verdi. Ringene blinker ikke med sveipen, bare ekkoet inni. Den røde ringen er `--ring-rod`, klart rød i de mørke palettene, der `--dyr` er
korall og ligner det oransje ekkoet. De lyse palettene har den ikke, og der er ringen `--dyr`. Trykk på et blipp går til kortet.
I temaet Radar er hvert selskap også et blipp på radaren i bakgrunnen, på samme sted og med samme ring (`--p1` … `--p6` og `--f1` … `--f6` på `<html>`):
`site/folger.js` setter antallet i `data-folger` på `<html>`, og `site/tema-radar.css` viser like mange blipp. Listene ligger bare i nettleseren (`localStorage`), som egne vekstanslag.

**Tilbake til listen:** «← Tilbake til listen» på aksjesiden og nettleserens tilbakeknapp går til fanen leseren kom fra, med samme søk, land, bransje,
sortering, åpne rad og kjøpsplan. Raden med aksjen står på samme sted i vinduet, også når listen er litt endret, for eksempel med din verdi i raden
eller den andre hovedfanen valgt på aksjesiden. Ble aksjen åpnet fra listen, går lenken tilbake i historikken, som tilbakeknappen. Ellers lastes listen på nytt.
«5 år» og «10 år» på aksjesiden lager ikke et nytt steg i historikken. Alt lagres bare i fanen i nettleseren (`sessionStorage`, og fanen også i `history.state`),
se `site/index.html` og `site/aksje.html`.

**Besøksteller:** Begge sidene laster GoatCounter. Alle tallene ligger på https://aksjeverdi.goatcounter.com, og fanen «Besøk» på forsiden viser antall besøk. Fanen krever at «Allow adding visitor counts on your website» er slått på i innstillingene der.

Alle selskaper med aksjeside får grafer. Tallene bak dem ligger i `grafer/<TICKER>.json`, så forsiden slipper å laste dem.

### Det du må klikke på i GitHub (én gang, ca. 10 minutter)

1. **Slå på nettsiden:** Repoet → **Settings** → **Pages** (i menyen til venstre) → under «Build and deployment»,
   velg **Source: GitHub Actions**. Det er alt.
2. **Telegram og SEC** (hopp over Telegram hvis du bare vil bruke nettsiden): **Settings** →
   **Secrets and variables** → **Actions** → **New repository secret**, og legg inn
   `SEC_USER_AGENT` (navn og e-post, SEC krever det), `TELEGRAM_BOT_TOKEN` og `TELEGRAM_CHAT_ID`.
   Slik får du token og chat-id: søk opp **@BotFather** i Telegram, send `/newbot` og følg instruksene.
   Send «hei» til den nye boten, og åpne `https://api.telegram.org/bot<TOKEN>/getUpdates`. Tallet etter `"chat":{"id":` er chat-id-en.
3. **Første kjøring:** **Actions** → «Screener for kvalitetsaksjer» → **Run workflow** → **Run workflow**.
   Etter ca. 15 minutter ligger resultatet på nettsiden.

Vil du ha en annen sikkerhetsmargin, legg inn variabelen `RABATT` (f.eks. `0.30`) under
Settings → Secrets and variables → Actions → **Variables**.

Kjøre lokalt: `python -m aksjeverdi.screener full --tickers AAPL,MSFT --ingen-telegram --ut _site`

### Knapp for ny analyse på aksjesiden (valgfritt, én gang)

På hver aksjeside kan du trykke «Lag ny analyse». Knappen trenger en GitHub-nøkkel som bare får starte jobber i dette repoet:

1. GitHub → profilbildet → **Settings** → **Developer settings** → **Personal access tokens** → **Fine-grained tokens** → **Generate new token**.
2. Navn: `aksjeverdi-knapp`. Utløp: velg det lengste du vil. **Repository access:** Only select repositories → `Aksjeverdi`.
3. **Permissions** → Repository permissions → **Actions: Read and write**. Ingenting annet.
4. **Generate token**, kopier nøkkelen og lim den inn i feltet på en aksjeside. Den lagres bare i nettleseren din.

## Makroanalysen (aksjeverdi/makro.py)

Hver kvalitetsaksje har en kort beskrivelse og en makroanalyse i `tekster/<TICKER>.json`, som aksjesiden viser i denne rekkefølgen:

1. **Siden forrige analyse** (fra og med andre måned): hva som er nytt siden sist (ny kvartalsrapport, kursendring, hva som skjedde
   med det leseren skulle følge med på, og om anslaget er endret), og en tabell over analysene med dato, kurs, hva kursen forutsetter,
   det mest sannsynlige anslaget for veksten i fri kontantstrøm per aksje og hva det tilsvarer i verdi per aksje (`endret`, `historikk`,
   `verdi`, høyst 24 analyser).
2. **Kortversjonen** (`kort`): retningen i prosent, den viktigste driveren eller trusselen, og hva dagens kurs forutsetter mot det
   som er mest sannsynlig, uten beløp.
3. **Følg med på** (`folg`): én eller to konkrete ting som avgjør om anslaget holder. Neste analyse forteller hva som skjedde med dem.
   Under står en lenke som velger **«Analysens anslag»** under «Prøv egne tall» øverst på siden, så vekstlinjen flyttes til
   analysens mest sannsynlige vekst med ett trykk (`anslag`).
4. Knappen **«Detaljert makro»** viser hele analysen (`makro`) i seks avsnitt med faste etiketter: «Siste kvartal», «Bransje og
   økonomi», «Hvorfor kursen er lav», «Fri kontantstrøm nå», «Fri kontantstrøm framover» og «Konklusjon». Gjeld og innsidehandel
   står i konklusjonen når de betyr noe.

Analysen nevner ikke modellens beregnede verdi, fordi den bygger på en mekanisk vekstrate. I stedet sier den hva dagens kurs
forutsetter om veksten i fri kontantstrøm per aksje (`forutsetter`), hva som er mest sannsynlig ut fra siste kvartalsrapport og
ferske nyheter (`anslag`), og hva aksjen er verdt i noen hva-hvis-scenarier. Reglene står i `SYSTEM` i `aksjeverdi/tekster.py`.

Den månedlige oppdateringen skrives av Claude i en Claude Code-økt (planlagt oppgave), uten API:

    python -m aksjeverdi.makro liste                 # kvalitetsaksjene som mangler analyse eller har en eldre enn 20 dager, billigste først
    python -m aksjeverdi.makro grunnlag DXC MAT      # modellens tall, tabell over fri kontantstrøm og verdi, utdrag av siste kvartalsrapport og nyheter
    python -m aksjeverdi.makro scenario DXC 5 10 -3 --normalt 2.10   # hva kursen forutsetter, og verdien med 5, 10 og −3 % vekst fra normalt nivå
    python -m aksjeverdi.makro lagre DXC utkast.txt  # kontrollerer teksten og skriver tekster/DXC.json

Slik skrives hver analyse, i tillegg til reglene i `SYSTEM`:

- Les siste kvartalsrapport og søk etter ferske nyheter. Kursbevegelser forklares bare når årsaken er bekreftet i nyhetene,
  ellers oppgis dato og størrelse.
- Velg et **normalt nivå** for fri kontantstrøm per aksje i dag, uten engangsposter som tollrefusjoner, uvanlige lagerendringer
  eller forskuddsbetalinger. Er modellens utgangspunkt et godt bilde av dagens nivå, brukes det (`--normalt` kan da sløyfes).
- Kjør `scenario` med den mest sannsynlige veksten først, deretter et sterkt og et svakt scenario, alle regnet fra det normale nivået.
  `ANSLAG` er veksten fra modellens utgangspunkt som gir samme verdi som den mest sannsynlige veksten (avrundet til nærmeste 0,5),
  slik at «Analysens anslag» på siden gir riktig verdi.
- KORT slutter med: «Dagens kurs forutsetter at fri kontantstrøm per aksje vokser med rundt X % i året de neste fem årene, mens det
  mest sannsynlige er vekst på rundt Y % i året, regnet fra et utgangspunkt som er [ordene fra `scenario`] dagens nivå. Med modellens
  avkastningskrav på N % ser aksjen [vurderingen] ut.» X og Y skrives i hele prosent, med én desimal når de ellers blir like,
  eller når Y ligger nær en halv.
- Vurderingen kommer av kursen mot verdien med den mest sannsynlige veksten: innen 10 % er aksjen rimelig priset, 10–17 % under er
  den litt billig og minst 18 % under billig, 10–17 % over litt dyr og minst 18 % over dyr.
- Aksjer med 11 % avkastningskrav fordi de er gjeldstunge: ta med verdien med 9 % (`--krav 9`) i «Fri kontantstrøm framover» og i
  vurderingen.
- «Fri kontantstrøm framover» gir den mest sannsynlige veksten fra det normale nivået, hva den tilsvarer fra modellens utgangspunkt,
  fri kontantstrøm per aksje om fem år og verdien i dag med avkastningskravet, deretter «Hvis …»-scenariene, og viser til slutt til
  tabellen «Hva er aksjen verdt i ulike scenarier?».
- Konklusjonen sier hva kursen forutsetter, sammenlignet med scenariene, verdien med den mest sannsynlige veksten og avviket i
  prosent, styrker og risiko, innsidehandel og vurderingen. Er modellens utgangspunkt eller egen vekst misvisende, anbefales
  «Analysens anslag» under «Prøv egne tall» øverst på siden.
- Tall i modellen som ser feil ut, rettes ikke i analysen, men føres opp som mulige datafeil.

Siste kvartalsrapport hentes fra SEC (børsmeldingen med kvartalstallene, 8-K eller 6-K) og for norske selskaper fra NewsWeb.
Knappen «Lag ny analyse» på aksjesiden bruker API-et (`tekster.py`, arbeidsflyten «Ny analyse med API»), og bare når noen trykker.

## Gammel modell (kjøres bare manuelt)

Den første modellen (etter NVIDIA-dokumentet) kan fortsatt kjøres fra Actions → «Gammel modell (manuell)». Den går gjennom S&P 500,
verdsetter dem etter metoden i NVIDIA-dokumentet og sender et Telegram-varsel med kandidatene.

## Metoden (aksjeverdi/valuation.py)

- **Verdi i dag:** P = basis × (1 − g/ROE) / (r − g), der basis = laveste av EPS og fri kontantstrøm per aksje.
- **Avkastningskrav r** = risikofri rente (5 %) + risikopåslag ut fra driftsresultatet siste 7 år (et år med negativt nettoresultat teller også som underskuddsår)
  (1,3 % / 2,7 % / 4 % / 7 % / 13 %).
- **Langsiktig vekst g:** syklisk (energi, materialer) 1 %, moden 2,5 %, kvalitet 3 %
  (kvalitet = ROE minst 20 % og ingen underskudd siste 7 år). Er ROE ≤ r settes g = 0.
- **Basis:** fri kontantstrøm siste år, men et engangsutslag byttes ut med året før. Banker og forsikring bruker EPS.
- **Vekst neste 5 år** (aksjeverdi/vekst.py), slik Knut gjør det for hånd:
  1. Historisk vekst (CAGR siste inntil 5 år) for både FCF og resultat, den laveste brukes.
  2. Engangsutslag tas ut: et år som er over 2x eller under halvparten av nabo-årene, eller et siste år
     som er over 2x året før etter stabile år (Orkla-eksempelet). Ekte vekst over flere år (NVIDIA) beholdes.
  3. Demping: 0–10 % beholder 90 %, 10–30 % beholder 60 %, over 30 % beholder 45 %. Maks 30 %.
     Eksempel: 5 % → 4,5 %, 20 % → 15 %, 50 % → 30 %.
  4. Underskudd i perioden halverer veksten.
  5. `overstyring.csv` vinner alltid (vekst, utbyttevekst og g per selskap).
  Valgt vekst og begrunnelsen står i hvert varsel.
- **Verdi om 5 år** = verdien med FCF om 5 år + sum utbytte de 5 årene. CAGR = (verdi om 5 år / kurs)^(1/5) − 1.
- **Kurs som oppfyller CAGR-kravet:** kursen som gir akkurat 12 % CAGR (tilsvarer «sms-varsel på 99 kr» i dokumentet).

**Varsel sendes når** verdiskapning (ROE − r) er positiv, kursen er under eller innen 5 % over verdien i dag,
og CAGR over 5 år er minst 12 %. Gjeld over 40 % av egenkapitalen vises som advarsel.

## Data

- Regnskap: SEC EDGAR (XBRL, siste 10-K). Driftsresultat, nettoresultat, kontantstrøm fra drift, capex,
  utbytte, egenkapital og rentebærende gjeld. ROE = snitt siste inntil 5 år.
- Kurs: Yahoo Finance, med Stooq som reserve.
- S&P 500-listen: github.com/datasets/s-and-p-500-companies.

Hele resultatet (alle selskaper) lastes opp som `verdsettelse.csv` under hver kjøring i Actions-fanen.

## Oppsett (GitHub → Settings → Secrets and variables → Actions)

| Secret | Innhold |
|---|---|
| `TELEGRAM_BOT_TOKEN` | Token fra @BotFather |
| `TELEGRAM_CHAT_ID` | Din chat-id |
| `SEC_USER_AGENT` | Navn og e-post, f.eks. `Knut Hansen knut@eksempel.no` (SEC krever kontaktinfo) |

Endre krav uten å røre koden ved å legge inn variabler `RISIKOFRI_RENTE`, `CAGR_KRAV` eller `TOLERANSE`
(som desimaltall, f.eks. `0.12`).

## Kjøre lokalt

```
python -m aksjeverdi.screen --tickers NVDA,AAPL --ingen-telegram
python -m pytest
```
