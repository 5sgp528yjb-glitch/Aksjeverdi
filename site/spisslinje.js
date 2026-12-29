// Spisslinjen i temaet Cyberpunk: selskapene leseren følger, på en vannrett linje. Billig til venstre, beregnet verdi i
// midten og dyrt til høyre: plassen er kursen mot beregnet verdi, fra 100 % lavere (helt til venstre) til 100 % høyere
// eller mer (helt til høyre), som på radaren. Hvert selskap er en spiss med tickeren på toppen, og høyden er børsverdien,
// på en logaritmisk skala fra 1 mrd. til 5 000 mrd. dollar, så små selskaper også synes. Uten børsverdi står spissen
// halvveis opp. Står to navn for tett, flyttes det ene opp, med en prikket strek ned til spissen.
// Linjen skurrer hele tiden, som et levende signal, og en lysende puls går fra venstre mot høyre. For den som har slått av
// bevegelse, står den stille. Linjen tegnes bare når den synes: de andre temaene skjuler den (.spisslinje i index.html).
const SPISSLINJE = {
  MIN: 1e9, MAKS: 5e12,
  // rader: { ticker, k (kursen mot beregnet verdi), b (børsverdi i dollar), over (true/false/null) }
  lag(rader, { bredde = 400, hoyde = 96 } = {}) {
    const B = bredde / 2 - 6, y0 = hoyde - 22, topp = hoyde - 52;
    const høyde = b => b > 0 ? 10 + topp * Math.min(1, Math.max(0, Math.log10(b / this.MIN) / Math.log10(this.MAKS / this.MIN))) : 10 + topp / 2;
    const spisser = rader.filter(r => r.k > 0).map(r => ({ ...r, x: Math.max(-1, Math.min(1, r.k - 1)) * B, h: høyde(r.b) }))
      .sort((a, c) => a.x - c.x);
    const plassert = [];
    for (const s of spisser) {
      s.ty = s.h + 5;
      for (const q of plassert) if (Math.abs(q.x - s.x) < s.ticker.length * 4 + q.ticker.length * 4 + 4 && Math.abs(q.ty - s.ty) < 12) s.ty = q.ty + 12;
      plassert.push(s);
    }
    const navn = spisser.map(s => `<text x="${s.x.toFixed(1)}" y="${(y0 - s.ty).toFixed(1)}" text-anchor="middle">${esc(s.ticker)}</text>` +
      (s.ty > s.h + 6 ? `<path class="ledd" d="M${s.x.toFixed(1)} ${(y0 - s.h - 2).toFixed(1)}V${(y0 - s.ty + 3).toFixed(1)}"/>` : "")).join("");
    const id = "sl" + Math.random().toString(36).slice(2, 8);
    const tekst = spisser.map(s => `${s.ticker} ${motVerdiTekst(s.k)}`).join(", ");
    const svg = `<svg class="spisser" viewBox="${-bredde / 2} 0 ${bredde} ${hoyde}" role="img" aria-label="Linje fra billig til dyrt: ${esc(tekst)}.">
      <defs><linearGradient id="${id}" x1="${-B}" x2="${B}" gradientUnits="userSpaceOnUse"><stop offset=".5" stop-color="var(--god)"/><stop offset=".5" stop-color="var(--ring-rod, var(--dyr))"/></linearGradient>
      <radialGradient id="${id}p"><stop offset="0" stop-color="#fff" stop-opacity=".9"/><stop offset="1" stop-color="var(--god)" stop-opacity="0"/></radialGradient></defs>
      <path class="signal" stroke="url(#${id})" d=""/>
      <circle class="puls" r="5" cy="${y0}" cx="${-B}" fill="url(#${id}p)"/>
      <path class="midt" d="M0 ${y0 - 7}V${y0 + 7}"/>${navn}
      <text class="liten" x="${-B}" y="${y0 + 17}">BILLIG</text><text class="liten" x="0" y="${y0 + 17}" text-anchor="middle">BEREGNET VERDI</text><text class="liten" x="${B}" y="${y0 + 17}" text-anchor="end">DYRT</text>
      </svg>`;
    return { svg, start: boks => this.start(boks.querySelector("svg.spisser"), spisser, B, y0) };
  },
  // Skurringen: ny støy ca. 12 ganger i sekundet. Spissene skjelver litt i høyden. Står stille når linjen ikke synes.
  start(svg, spisser, B, y0) {
    if (!svg) return;
    const signal = svg.querySelector(".signal"), puls = svg.querySelector(".puls");
    const rolig = matchMedia("(prefers-reduced-motion: reduce)").matches;
    let frø = 7;
    const støy = () => rolig ? (frø = (frø * 9301 + 49297) % 233280, frø / 233280 - 0.5) : Math.random() - 0.5;
    const tegn = (t) => {
      let d = `M${-B} ${y0}`;
      const ferdig = new Set();
      for (let x = -B; x <= B; x += 2.5) {
        const s = spisser.find(s => x >= s.x - 4.5 && x <= s.x + 3);
        if (s) {
          if (!ferdig.has(s)) { const h = s.h * (1 + støy() * (rolig ? 0 : 0.08)); d += `L${(s.x - 3).toFixed(1)} ${y0}L${s.x.toFixed(1)} ${(y0 - h).toFixed(1)}L${(s.x + 3).toFixed(1)} ${y0}`; ferdig.add(s); }
          continue;
        }
        const nær = Math.abs(x - (puls ? +puls.getAttribute("cx") : 1e9)) < 14 ? 2.2 : 1;   // pulsen rister mer
        d += `L${x.toFixed(1)} ${(y0 + støy() * 3 * nær + (støy() > 0.46 ? støy() * 9 : 0)).toFixed(1)}`;
      }
      signal.setAttribute("d", d);
      if (puls) puls.setAttribute("cx", (-B + ((t / 4000) % 1) * 2 * B).toFixed(1));
    };
    if (rolig) { puls?.remove(); tegn(0); return; }
    let sist = 0;
    const steg = t => {
      if (!svg.isConnected) return;
      if (t - sist > 80 && svg.getClientRects().length && !document.hidden) { sist = t; tegn(t); }
      requestAnimationFrame(steg);
    };
    tegn(0);
    requestAnimationFrame(steg);
  },
};
