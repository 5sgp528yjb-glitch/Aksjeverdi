# Skjulte temaer

Stuasje, Skipsbro og Sjøkart er tatt ut av temavelgeren, men ligger her så de kan hentes fram igjen.
Mappen ligger utenfor `site/`, så den kommer ikke med på nettsiden.

Slik hentes et tema tilbake:
1. Flytt `tema-<id>.css` og bildene og skriftene den bruker tilbake til `site/`.
   Public Sans og B612 ligger fortsatt i `site/`, fordi andre temaer bruker dem.
2. Legg temaet tilbake i listen `TEMAER` i `site/tema.js`, for eksempel
   `{ id: "sjokart", navn: "Sjøkart", lys: true }`.
