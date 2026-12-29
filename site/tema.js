// Temavelgeren. Lastes i <head> på begge sidene, så riktig tema er på plass før siden tegnes.
// Nytt tema: lag tema-<id>.css i denne mappen, med de samme fargevariablene som de andre, og legg til en linje her. Det øverste er forvalgt.
// Stuasje, Skipsbro og Sjøkart ligger i mappen skjulte-temaer og vises ikke.
// Siden bruker bare mørk modus: data-lys="natt" står alltid på <html>. Standard 1–4, Rederi, Børsen og Regnskapsbok har også
// dagfarger i css-filene sine, men de brukes ikke. Dagmodus kan tas inn igjen her, med valget Automatisk, Dag og Natt.
{
  const TEMAER = [
    { id: "standard", navn: "Standard 1" },
    { id: "rapport", navn: "Standard 2" },
    { id: "grafitt", navn: "Standard 3" },
    { id: "kontrast", navn: "Standard 4" },
    { id: "radar", navn: "Radar" },
    { id: "cyberpunk", navn: "Cyberpunk" },
    { id: "rederikontor", navn: "Rederi" },
    { id: "borsen", navn: "Børsen" },
    { id: "regnskapsbok", navn: "Regnskapsbok" },
    { id: "nordlys", navn: "Nordlys" },
  ];
  const rot = document.documentElement;
  const les = (n, ok, ellers) => { try { const v = localStorage.getItem(n); return ok(v) ? v : ellers; } catch { return ellers; } };
  const lagre = (n, v) => { try { localStorage.setItem(n, v); } catch {} };   // uten lagring varer valget bare til siden lukkes
  let tema = les("tema", v => TEMAER.some(t => t.id === v), TEMAER[0].id);
  // Fargen på nettleserens egen ramme følger temaet, og aksjesiden tegner grafene på nytt.
  const ferdig = () => {
    document.querySelector("meta[name=theme-color]").content = getComputedStyle(rot).getPropertyValue("--bg").trim();
  };
  const byttet = () => { ferdig(); dispatchEvent(new Event("temabytte")); };

  rot.dataset.lys = "natt";
  document.write(`<link rel="stylesheet" id="temafil" href="tema-${tema}.css">`);   // holder igjen visningen til temaet er lastet
  addEventListener("load", ferdig);

  addEventListener("DOMContentLoaded", () => {
    const boks = document.getElementById("temavelger");
    boks.innerHTML = `<summary>Tema</summary><div class="temaliste">
      <div role="group" aria-label="Tema">${TEMAER.map(t => `<button type="button" data-tema="${t.id}">${t.navn}</button>`).join("")}</div></div>`;
    const merk = () => boks.querySelectorAll("button").forEach(k => k.setAttribute("aria-pressed", k.dataset.tema === tema));
    merk();
    const velgTema = id => {
      tema = id; lagre("tema", tema);
      const ny = document.createElement("link");
      ny.rel = "stylesheet"; ny.href = `tema-${tema}.css`;
      ny.onload = () => { document.getElementById("temafil").remove(); ny.id = "temafil"; byttet(); };
      ny.onerror = () => ny.remove();
      document.getElementById("temafil").after(ny);
    };
    const lukk = () => { boks.open = false; };
    boks.addEventListener("click", e => {
      const nyttTema = e.target.closest("button")?.dataset.tema;
      if (!nyttTema) return;
      lukk(); boks.firstElementChild.focus();
      if (nyttTema !== tema) velgTema(nyttTema);
      merk();
    });
    document.addEventListener("click", e => { if (!boks.contains(e.target)) lukk(); });
    boks.addEventListener("keydown", e => { if (e.key === "Escape" && boks.open) { lukk(); boks.firstElementChild.focus(); } });
  });
}
