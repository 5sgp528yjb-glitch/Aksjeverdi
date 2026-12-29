// Egne vekstanslag: veksten leseren har lagret for en aksje med «Lagre vekstanslag» på aksjesiden.
// Lagres bare i denne nettleseren (localStorage), som temaet, så andre som besøker siden, ser dem ikke.
// Et anslag er { g: vekst, r: avkastningskrav eller null, lagret: "2026-12-28" }. r er null når leseren
// ikke har endret avkastningskravet, og da brukes modellens krav for selskapet, også om det endres senere.
const EGNE = {
  NOKKEL: "egne_vekstanslag",
  alle() {
    try { const a = JSON.parse(localStorage.getItem(this.NOKKEL)); return a && typeof a === "object" ? a : {}; } catch { return {}; }
  },
  finn(ticker) { const a = this.alle()[ticker]; return a && Number.isFinite(a.g) ? a : null; },
  skriv(alle) { try { localStorage.setItem(this.NOKKEL, JSON.stringify(alle)); } catch {} },   // uten lagring varer listen bare til siden lukkes
  lagre(ticker, g, r) { const a = this.alle(); a[ticker] = { g, r, lagret: new Date().toISOString().slice(0, 10) }; this.skriv(a); },
  fjern(ticker) { const a = this.alle(), gammel = a[ticker]; delete a[ticker]; this.skriv(a); return gammel; },
  // Legger et fjernet anslag tilbake, med datoen det hadde.
  angre(ticker, anslag) { const a = this.alle(); a[ticker] = anslag; this.skriv(a); },
};

// Verdien med en annen vekst, regnet som i kvalitet.py og på aksjesiden: vekst g i aar år (5, eller 10 i fanen «10 år»),
// gradvis ned mot evig vekst ge de neste 5 årene, så evig vekst, neddiskontert med avkastningskravet r.
function verdiMedVekst(base, g, r, ge, aar = 5) {
  if (!(base > 0) || !(r > ge)) return null;
  const ned = 5, slutt = aar + ned;
  let cf = base, sum = 0;
  for (let t = 1; t <= slutt; t++) { cf *= 1 + (t <= aar ? g : g - (g - ge) * (t - aar) / ned); sum += cf / (1 + r) ** t; }
  return sum + cf * (1 + ge) / (r - ge) / (1 + r) ** slutt;
}

// «28. des. 2026»
const datoKort = s => s ? new Date(s + "T12:00").toLocaleDateString("nb-NO", { day: "numeric", month: "short", year: "numeric" }) : "";
