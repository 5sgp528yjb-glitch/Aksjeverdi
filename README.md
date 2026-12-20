# Aksjeverdi

Prosjekt, Verdivurdering av aksjer, 5 års sparehorisont. Mål: Bedre avkastning enn bankens rente.

## Screener for kvalitetsaksjer (nettside)

**Nettside:** https://5sgp528yjb-glitch.github.io/Aksjeverdi/

Programmet leter gjennom hele S&P 500, finner kvalitetsselskaper, regner ut verdien og en kjøpskurs
20 % under verdien, og varsler på Telegram når en kvalitetsaksje faller under kjøpskursen.

| Når | Hva skjer |
|---|---|
| Lørdag kl. 07 | Alle regnskap leses på nytt fra SEC. Nye kvartalsrapporter gir ny verdi og kjøpskurs. |
| Hverdager kl. 23:30 | Nye kurser for kvalitetsaksjene. Telegram-varsel hvis en har falt under kjøpskursen. |
| Den 1. i måneden | Månedens kjøpsplan på Telegram: hvilke kvalitetsaksjer er under kjøpskurs nå. |

**Reglene** (aksjeverdi/modell.py, de samme som i backtesten og i «Kvalitet og kursvarsel mal.xlsx»):
1. Kvalitet, alle seks må være oppfylt: ROIC (median 5 år) minst 12 %, driftsoverskudd hvert av de siste
   5 årene, positiv fri kontantstrøm (høyst ett svakt år), voksende fri kontantstrøm per aksje,
   netto gjeld under 3 års fri kontantstrøm og aksjeantall som øker maks 2 % i året.
2. Verdi: fri kontantstrøm per aksje etter aksjebonuser («owner earnings»), historisk vekst (maks 15 %)
   i 5 år, deretter gradvis ned til 3 %, diskontert med 9 %.
3. Kjøpskurs = verdi minus 20 % sikkerhetsmargin. Grahams tall vises som sammenligning.

Banker og forsikring er utelatt (fri kontantstrøm passer ikke for dem).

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

## Månedlige tekster (beskrivelse og makro)

Den 2. hver måned skriver Claude en kort beskrivelse og en makroanalyse for kvalitetsaksjene som er under kjøpskurs.
Krever secret `ANTHROPIC_API_KEY`. Vil du ha tekst for en bestemt aksje: Actions → «Månedlige tekster» →
Run workflow, og skriv tickeren (f.eks. `IT`).

## Data

- Regnskap: SEC EDGAR (XBRL). Innsidehandel: SEC Form 4.
- Kurs og splitter: Yahoo Finance.
- S&P 500-listen: github.com/datasets/s-and-p-500-companies.

## Kjøre tester

```
python -m pytest
```
