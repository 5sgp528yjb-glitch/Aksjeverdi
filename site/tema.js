// Temavelgeren. Lastes i <head> på begge sidene, så riktig tema er på plass før siden tegnes.
// Nytt tema: lag tema-<id>.css i denne mappen, med de samme fargevariablene som de andre, og legg til en linje her. Det øverste er forvalgt.
// Stuasje, Skipsbro og Sjøkart ligger i mappen skjulte-temaer og vises ikke.
// lys: true betyr at temaet har dagmodus og nattmodus, se tema-standard.css.
{
  const TEMAER = [
    { id: "radar", navn: "Radar" },
    { id: "standard", navn: "Standard 1", lys: true },
    { id: "rapport", navn: "Standard 2", lys: true },
    { id: "grafitt", navn: "Standard 3", lys: true },
    { id: "kontrast", navn: "Standard 4", lys: true },
    { id: "cyberpunk", navn: "Cyberpunk" },
    { id: "rederikontor", navn: "Rederi", lys: true },
    { id: "borsen", navn: "Børsen", lys: true },
    { id: "regnskapsbok", navn: "Regnskapsbok", lys: true },
    { id: "nordlys", navn: "Nordlys" },
  ];
  const LYS = [["auto", "Automatisk"], ["dag", "Dag"], ["natt", "Natt"]];
  const rot = document.documentElement, mørkt = matchMedia("(prefers-color-scheme: dark)");
  const les = (n, ok, ellers) => { try { const v = localStorage.getItem(n); return ok(v) ? v : ellers; } catch { return ellers; } };
  const lagre = (n, v) => { try { localStorage.setItem(n, v); } catch {} };   // uten lagring varer valget bare til siden lukkes
  let tema = les("tema", v => TEMAER.some(t => t.id === v), TEMAER[0].id), lys = les("lys", v => LYS.some(l => l[0] === v), "auto");
  const harLys = () => !!TEMAER.find(t => t.id === tema).lys;
  const settLys = () => { rot.dataset.lys = harLys() && lys !== "auto" ? lys : mørkt.matches ? "natt" : "dag"; };
  // Fargen på nettleserens egen ramme følger temaet, og aksjesiden tegner grafene på nytt.
  const ferdig = () => {
    document.querySelector("meta[name=theme-color]").content = getComputedStyle(rot).getPropertyValue("--bg").trim();
  };
  const byttet = () => { ferdig(); dispatchEvent(new Event("temabytte")); };

  settLys();
  document.write(`<link rel="stylesheet" id="temafil" href="tema-${tema}.css">`);   // holder igjen visningen til temaet er lastet
  addEventListener("load", ferdig);
  mørkt.addEventListener("change", () => { settLys(); if (harLys() && lys === "auto") byttet(); });

  addEventListener("DOMContentLoaded", () => {
    const boks = document.getElementById("temavelger");
    const knapper = (type, liste) => liste.map(([id, navn]) => `<button type="button" data-${type}="${id}">${navn}</button>`).join("");
    boks.innerHTML = `<summary>Tema</summary><div class="temaliste">
      <div role="group" aria-label="Tema">${knapper("tema", TEMAER.map(t => [t.id, t.navn]))}</div>
      <div role="group" aria-label="Lys" id="lysboks"><p>Lys</p>${knapper("lys", LYS)}</div></div>`;
    const merk = () => {
      boks.querySelectorAll("button").forEach(k => k.setAttribute("aria-pressed", k.dataset.tema ? k.dataset.tema === tema : k.dataset.lys === lys));
      document.getElementById("lysboks").hidden = !harLys();
    };
    merk();
    const velgTema = id => {
      tema = id; lagre("tema", tema); settLys();
      const ny = document.createElement("link");
      ny.rel = "stylesheet"; ny.href = `tema-${tema}.css`;
      ny.onload = () => { document.getElementById("temafil").remove(); ny.id = "temafil"; byttet(); };
      ny.onerror = () => ny.remove();
      document.getElementById("temafil").after(ny);
    };
    const lukk = () => { boks.open = false; };
    boks.addEventListener("click", e => {
      const { tema: nyttTema, lys: nyttLys } = e.target.closest("button")?.dataset ?? {};
      if (!nyttTema && !nyttLys) return;
      lukk(); boks.firstElementChild.focus();
      if (nyttTema && nyttTema !== tema) velgTema(nyttTema);
      if (nyttLys && nyttLys !== lys) { lys = nyttLys; lagre("lys", lys); settLys(); byttet(); }
      merk();
    });
    document.addEventListener("click", e => { if (!boks.contains(e.target)) lukk(); });
    boks.addEventListener("keydown", e => { if (e.key === "Escape" && boks.open) { lukk(); boks.firstElementChild.focus(); } });
  });
}
