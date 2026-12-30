// «Selskap følges»: selskapene leseren følger, høyst 12, i den rekkefølgen de ble fulgt. «Følg selskapet» på aksjesiden
// og søket i fanen «Selskap følges» på forsiden legger dem til. Hovedfanene «5 år» og «10 år» har hver sin liste, og
// listen som gjelder, er den for hovedfanen som er valgt (?aar=10 i adressen, periode.js). Listene lagres bare i denne
// nettleseren (localStorage), som egne vekstanslag, så andre som besøker siden, ser dem ikke, og mobil og PC har hver sine.
// Et selskap er { t: ticker, fra: "2026-12-29", k: 0.95, o: false }, der k er kursen mot beregnet verdi sist tallene ble
// lastet (null uten beregnet verdi), og o er om kursen er over verdien: din verdi fra listen over egne vekstanslag, ellers
// beregnet verdi fra modellen (null uten verdi). Forsiden oppdaterer dem hver gang fanen tegnes.
// Radarene er snudd: langt ute er kursen lav mot beregnet verdi, og nær midten er den høy, som en fare som nærmer seg.
// Hvert selskap er et blipp på radaren i temaet Radar, på samme sted som på radaren i fanen. Antallet i listen som
// gjelder, står i data-folger på <html>, plassene i --p1 … --p12 og fargen på ringen rundt i --f1 … --f12: grønn under
// verdien og rød over (tema-radar.css). Cyberpunk bruker --x1 … --x12 og --y1 … --y12 i stedet, som tall fra 0 til 1, til trekantene. Det settes her, i <head>, så
// blippene er der fra første stund, og det følger med når hovedfanen byttes (merk()) og når listen endres i en annen
// fane i nettleseren.
const FOLGER = {
  MAKS: 12,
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
  skriv(alle, aar) { try { localStorage.setItem(this.nokkel(aar), JSON.stringify(alle)); } catch {} this.merk(); },
  // Kursen mot beregnet verdi for en rad fra data.json, eller null når selskapet ikke har beregnet verdi.
  tall: x => x && x.verdi > 0 && x.kurs > 0 && x.kurs_mot_verdi > 0 ? +x.kurs_mot_verdi.toFixed(4) : null,
  // Avstanden fra midten av radaren, som del av radien: kursen ved 0 er kanten, og beregnet verdi er halvveis ut. Ingen står
  // nærmere midten enn halve avstanden til den innerste ringen (1/8 av radien), heller ikke de uten beregnet verdi.
  avstand: k => Math.max(0.125, k > 0 ? 1 - Math.min(k, 2) / 2 : 0),
  // Vinkelen i grader, med klokka fra toppen: selskapene står med like stor avstand rundt skiven, i den rekkefølgen de ble fulgt.
  // Ingen står rett til høyre (90°), der radaren i bakgrunnen går ut av skjermen på PC: de to nærmeste står like langt over og under.
  vinkel: (i, n) => (450 - 180 / n + i * 360 / n) % 360,
  // Gir false når selskapet allerede følges, eller når 12 selskaper følges.
  // info er { k, o } når de er kjent.
  folg(ticker, info = {}) {
    const a = this.alle();
    if (a.some(x => x.t === ticker) || a.length >= this.MAKS) return false;
    a.push({ t: ticker, fra: new Date().toISOString().slice(0, 10), ...info });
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
  // Nye tall for listen i hovedfanen aar (5 eller 10): info(ticker) gir { k, o }, eller bare { k }. Skriver bare når noe er endret.
  oppdater(aar, info) {
    const a = this.alle(aar);
    let endret = false;
    for (const f of a) {
      const ny = info(f.t);
      if (ny) for (const n of ["k", "o"]) if (n in ny && f[n] !== ny[n]) { f[n] = ny[n]; endret = true; }
    }
    if (endret) this.skriv(a, aar); else this.merk();
  },
  // Antallet blipp, og plassen til hvert: x og y i prosent av radarskiven. Avstanden er 85 % av den i fanen, så hele
  // blippet synes også når skiven går litt ut av skjermen til høyre på PC.
  // Et selskap som ble fulgt før k fantes, står på den faste plassen i tema-radar.css til forsiden har lastet tallene.
  merk() {
    const a = this.alle(), rot = document.documentElement;
    rot.dataset.folger = a.length;
    for (let i = 0; i < this.MAKS; i++) {
      const p = `--p${i + 1}`, f = `--f${i + 1}`;
      if (i < a.length && typeof a[i].o === "boolean") rot.style.setProperty(f, a[i].o ? "var(--ring-rod, var(--dyr))" : "var(--god)");   // --ring-rod: se ringFarge i index.html
      else rot.style.removeProperty(f);
      if (i >= a.length || a[i].k === undefined) { rot.style.removeProperty(p); rot.style.removeProperty(`--x${i + 1}`); rot.style.removeProperty(`--y${i + 1}`); continue; }
      const d = 0.85 * this.avstand(a[i].k), v = this.vinkel(i, a.length) * Math.PI / 180;
      rot.style.setProperty(p, `${(50 + 50 * d * Math.sin(v)).toFixed(1)}% ${(50 - 50 * d * Math.cos(v)).toFixed(1)}%`);
      rot.style.setProperty(`--x${i + 1}`, (0.5 + 0.5 * d * Math.sin(v)).toFixed(3)); rot.style.setProperty(`--y${i + 1}`, (0.5 - 0.5 * d * Math.cos(v)).toFixed(3));
    }
  },
};
FOLGER.merk();
addEventListener("storage", e => { if (FOLGER.erNokkel(e.key)) FOLGER.merk(); });
