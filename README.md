# Aksjeverdi

Prosjekt, Verdivurdering av aksjer, 5 års sparehorisont. Mål: Bedre avkastning enn bankens rente.

Hver morgen (tirsdag til lørdag, ca. 06:15 norsk tid) går GitHub Actions gjennom alle selskapene i S&P 500,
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
- **Kjøp under:** kursen som gir akkurat 12 % CAGR (tilsvarer «sms-varsel på 99 kr» i dokumentet).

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
