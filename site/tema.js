// Temavelgeren. Lastes i <head> på begge sidene, så riktig tema er på plass før siden tegnes.
// Nytt tema: lag tema-<id>.css i denne mappen, med de samme fargevariablene som de andre, og legg til en linje her.
// lys: true betyr at temaet har dagmodus og nattmodus, se tema-sjokart.css.
{
  const TEMAER = [
    { id: "cyberpunk", navn: "Cyberpunk" },
    { id: "sjokart", navn: "Sjøkart", lys: true },
    { id: "skipsbro", navn: "Skipsbro", lys: true },
    { id: "rederikontor", navn: "Rederi", lys: true },
    { id: "stuasje", navn: "Stuasje", lys: true },
    { id: "borsen", navn: "Børsen", lys: true },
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
    const valg = (liste, valgt) => liste.map(([id, navn]) => `<option value="${id}"${id === valgt ? " selected" : ""}>${navn}</option>`).join("");
    const boks = document.getElementById("temavelger");
    boks.innerHTML = `<label>Tema <select id="temavalg">${valg(TEMAER.map(t => [t.id, t.navn]), tema)}</select></label>
      <label id="lysboks"${harLys() ? "" : " hidden"}>Lys <select id="lysvalg">${valg(LYS, lys)}</select></label>`;
    document.getElementById("temavalg").addEventListener("change", e => {
      tema = e.target.value; lagre("tema", tema); settLys();
      document.getElementById("lysboks").hidden = !harLys();
      const ny = document.createElement("link");
      ny.rel = "stylesheet"; ny.href = `tema-${tema}.css`;
      ny.onload = () => { document.getElementById("temafil").remove(); ny.id = "temafil"; byttet(); };
      ny.onerror = () => ny.remove();
      document.getElementById("temafil").after(ny);
    });
    document.getElementById("lysvalg").addEventListener("change", e => { lys = e.target.value; lagre("lys", lys); settLys(); byttet(); });
  });
}
