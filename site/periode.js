// Hovedfanene «5 år» og «10 år» øverst på forsiden og aksjesiden. De velger hvor lenge veksten i beregnet verdi varer
// før den går gradvis ned mot evig vekst. «5 år» er modellen fra backtesten (kvalitet.py). «10 år» er en speiling av den:
// samme vekst, avkastningskrav og evig vekst, men veksten varer i 10 år og går ned mot evig vekst i år 11–15.
// Valget står i adressen (?aar=10), så det følger med når en aksje åpnes, og når siden lastes på nytt.
const PERIODE = {
  NED: 5,   // år med gradvis nedgang mot evig vekst etter vekstperioden, likt i begge fanene (NED_AAR i kvalitet.py)
  fraAdresse: () => new URLSearchParams(location.search).get("aar") === "10" ? 10 : 5,
  // En adresse med valgt periode: lenke("aksje.html?t=AAPL#egne", 10) gir «aksje.html?t=AAPL&aar=10#egne».
  lenke(adresse, aar) {
    const i = adresse.indexOf("#"), hash = i < 0 ? "" : adresse.slice(i), uten = i < 0 ? adresse : adresse.slice(0, i);
    return aar === 10 ? `${uten}${uten.includes("?") ? "&" : "?"}aar=10${hash}` : uten + hash;
  },
  // Adressen til siden som vises, med en annen periode. Resten av adressen beholdes.
  denne(aar, medHash = true) {
    const p = new URLSearchParams(location.search);
    if (aar === 10) p.set("aar", "10"); else p.delete("aar");
    const s = p.toString();
    return location.pathname + (s ? `?${s}` : "") + (medHash ? location.hash : "");
  },
  // Tall i tekstene som følger perioden: <span data-aar="vekst">5</span> er årene med vekst, "ned" det første året
  // med nedgang mot evig vekst og "slutt" det siste. Elementer med data-bare="10" vises bare i fanen «10 år», og omvendt.
  skrivTekst(aar) {
    const tall = { vekst: aar, ned: aar + 1, slutt: aar + this.NED };
    document.querySelectorAll("[data-aar]").forEach(e => { e.textContent = tall[e.dataset.aar]; });
    document.querySelectorAll("[data-bare]").forEach(e => { e.hidden = +e.dataset.bare !== aar; });
    document.querySelectorAll("#periode [data-periode]").forEach(b => b.setAttribute("aria-selected", +b.dataset.periode === aar));
  },
};
