// «Selskap følges»: selskapene leseren følger, høyst 6, i den rekkefølgen de ble fulgt. «Følg selskapet» på aksjesiden
// og søket i fanen «Selskap følges» på forsiden legger dem til. Hovedfanene «5 år» og «10 år» har hver sin liste, og
// listen som gjelder, er den for hovedfanen som er valgt (?aar=10 i adressen, periode.js). Listene lagres bare i denne
// nettleseren (localStorage), som egne vekstanslag, så andre som besøker siden, ser dem ikke, og mobil og PC har hver sine.
// Et selskap er { t: ticker, fra: "2026-12-29" }.
// Hvert selskap er et blipp på radaren i temaet Radar. Antallet i listen som gjelder, står i data-folger på <html>
// (tema-radar.css). Det settes her, i <head>, så riktig antall blipp er der fra første stund, og det følger med når
// hovedfanen byttes (merk()) og når listen endres i en annen fane i nettleseren.
const FOLGER = {
  MAKS: 6,
  nokkel(aar = PERIODE.fraAdresse()) { return aar === 10 ? "selskap_folges_10" : "selskap_folges_5"; },
  erNokkel(k) { return k === null || k === "selskap_folges_5" || k === "selskap_folges_10"; },   // null: alt er slettet
  alle(aar) {
    try {
      const a = JSON.parse(localStorage.getItem(this.nokkel(aar)));
      return Array.isArray(a) ? a.filter(x => typeof x?.t === "string").slice(0, this.MAKS) : [];
    } catch { return []; }
  },
  folger(ticker) { return this.alle().some(x => x.t === ticker); },
  fullt() { return this.alle().length >= this.MAKS; },
  skriv(alle) { try { localStorage.setItem(this.nokkel(), JSON.stringify(alle)); } catch {} this.merk(); },
  // Gir false når selskapet allerede følges, eller når 6 selskaper følges.
  folg(ticker) {
    const a = this.alle();
    if (a.some(x => x.t === ticker) || a.length >= this.MAKS) return false;
    a.push({ t: ticker, fra: new Date().toISOString().slice(0, 10) });
    this.skriv(a);
    return true;
  },
  // Gir det som trengs for å angre: selskapet og plassen det hadde.
  slutt(ticker) {
    const a = this.alle(), i = a.findIndex(x => x.t === ticker);
    if (i < 0) return null;
    const [gammel] = a.splice(i, 1);
    this.skriv(a);
    return { gammel, i };
  },
  // Legger selskapet tilbake på samme plass, med datoen det hadde, hvis det fortsatt er plass.
  angre(fjernet) {
    const a = this.alle();
    if (!fjernet || a.length >= this.MAKS || a.some(x => x.t === fjernet.gammel.t)) return false;
    a.splice(Math.min(fjernet.i, a.length), 0, fjernet.gammel);
    this.skriv(a);
    return true;
  },
  merk() { document.documentElement.dataset.folger = this.alle().length; },
};
FOLGER.merk();
addEventListener("storage", e => { if (FOLGER.erNokkel(e.key)) FOLGER.merk(); });
