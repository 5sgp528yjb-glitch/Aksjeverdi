# Skjulte temaer

Stuasje, Skipsbro, Sjøkart, Standard 1 (standard), Standard 3 (grafitt), Standard 4 (kontrast), Rederi (rederikontor), Børsen (borsen), Regnskapsbok og Nordlys er tatt ut av temavelgeren, men ligger her så de kan hentes fram igjen.
Mappen ligger utenfor `site/`, så den kommer ikke med på nettsiden.

Slik hentes et tema tilbake:
1. Flytt `tema-<id>.css` og bildene og skriftene den bruker tilbake til `site/`.
   Public Sans, Share Tech Mono og Chakra Petch ligger fortsatt i `site/`, fordi temaene som vises bruker dem.
2. Legg temaet tilbake i listen `TEMAER` i `site/tema.js`, for eksempel
   `{ id: "sjokart", navn: "Sjøkart", lys: true }`.
