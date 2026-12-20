/* Logica del calendario delle Scadenze (funzioni pure, nessun accesso alla pagina).
   Unisce lo Scadenzario dell'Agenzia delle Entrate (archivio/scadenzario.json.gz.txt) e il calendario
   dello studio (scadenze_studio.js). Le date che cadono di sabato, domenica o festivo passano al primo
   giorno lavorativo (D.L. 70/2011, art. 7, c. 1, lett. h). Prove: node --test scripts/test_scadenze.mjs */
const SDZ = (() => {
  const MESI = ['gennaio', 'febbraio', 'marzo', 'aprile', 'maggio', 'giugno', 'luglio', 'agosto', 'settembre', 'ottobre', 'novembre', 'dicembre'];
  const MATERIE = ['lav', 'iva', 'loc', 'red', 'alt'];
  const TIPI = ['V', 'D', 'C', 'I'];
  const SCHEDA = 'https://www1.agenziaentrate.gov.it/servizi/scadenzario/main.php';
  const p2 = n => String(n).padStart(2, '0');
  const iso = d => `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}`;
  const mese = d => iso(d).slice(0, 7);

  function pasqua(y) {
    const a = y % 19, b = Math.floor(y / 100), c = y % 100, d = Math.floor(b / 4), e = b % 4, f = Math.floor((b + 8) / 25),
      g = Math.floor((b - f + 1) / 3), h = (19 * a + b - d - g + 15) % 30, i = Math.floor(c / 4), k = c % 4,
      l = (32 + 2 * e + 2 * i - h - k) % 7, m = Math.floor((a + 11 * h + 22 * l) / 451), n = h + l - 7 * m + 114;
    return new Date(y, Math.floor(n / 31) - 1, n % 31 + 1);
  }
  const cacheFestivi = new Map();
  function festivi(y) {
    if (!cacheFestivi.has(y)) {
      const p = pasqua(y);
      cacheFestivi.set(y, new Set([...['01-01', '01-06', '04-25', '05-01', '06-02', '08-15', '11-01', '12-08', '12-25', '12-26'].map(x => y + '-' + x),
        iso(new Date(y, p.getMonth(), p.getDate() + 1))]));
    }
    return cacheFestivi.get(y);
  }
  function lavorativo(d) {
    const x = new Date(d.getFullYear(), d.getMonth(), d.getDate());
    while (x.getDay() === 0 || x.getDay() === 6 || festivi(x.getFullYear()).has(iso(x))) x.setDate(x.getDate() + 1);
    return x;
  }

  /* Le regole dello studio diventano voci con data per l'anno indicato. */
  function espandi(regole, anno) {
    const out = [];
    for (const r of regole) {
      for (const m of r.mesi || [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]) {
        const ultimo = new Date(anno, m, 0).getDate();
        const g = (r.eccezioni && r.eccezioni[m]) || r.giorno;
        const d = new Date(anno, m - 1, g === 'fine' ? ultimo : Math.min(g, ultimo));
        const l = lavorativo(d), spostata = iso(l) !== iso(d);
        const s = spostata
          ? `${r.s} Il ${d.getDate()} ${MESI[d.getMonth()]} è ${d.getDay() === 6 ? 'sabato' : d.getDay() === 0 ? 'domenica' : 'festivo'}: il termine passa a ${l.toLocaleDateString('it-IT', { weekday: 'long', day: 'numeric', month: 'long' })}.`
          : r.s;
        out.push({ d: iso(l), k: 'studio-' + r.id + '-' + anno + '-' + p2(m), id: r.id, t: r.t.replace('{prec}', MESI[(m + 10) % 12]), s,
          m: r.m, a: r.a, c: r.c, norma: r.norma || '', studio: true, sempre: !!r.sempre });
      }
    }
    return out;
  }

  const linkScheda = v => {
    const [chi, cosa, come] = v.k.split('-'), [a, m, g] = v.d.split('-');
    return `${SCHEDA}?op=4&chi=${chi}&cosa=${cosa}&come=${come}&entroil=${g}-${m}-${a}`;
  };
  const ordina = (a, b) => MATERIE.indexOf(a.m) - MATERIE.indexOf(b.m) || a.t.localeCompare(b.t, 'it');

  /* Mappa giorno -> voci. Le voci dell'Agenzia si mostrano sempre; quelle dello studio con sempre:false solo dove
     l'Agenzia non ha ancora pubblicato (mese assente, oppure mese futuro non completo e giorno senza voci). */
  function unisci(agz, studio, oggi) {
    const M = new Map(), visti = new Set();
    const metti = v => { if (!M.has(v.d)) M.set(v.d, []); M.get(v.d).push(v); };
    for (const v of (agz && agz.voci) || []) {
      if (visti.has(v.d + '|' + v.k)) continue;
      visti.add(v.d + '|' + v.k);
      metti({ ...v, studio: false, sempre: false, link: linkScheda(v) });
    }
    const pubblicati = new Set((agz && agz.mesi) || []), meseOggi = mese(oggi);
    const completo = m => !!agz && (m < agz.ultimo_mese || m <= meseOggi);
    for (const v of studio) {
      const m = v.d.slice(0, 7);
      if (v.sempre) { metti({ ...v, provvisoria: false }); continue; }
      const agzGiorno = (M.get(v.d) || []).some(x => !x.studio);
      if (!agz || !pubblicati.has(m) || (!completo(m) && !agzGiorno)) metti({ ...v, provvisoria: true });
    }
    for (const l of M.values()) l.sort(ordina);
    return M;
  }

  /* Filtri: cliente (lettera A-I o ''), materie (Set), tipi (Set di V D C I; con tutti e 4 passano anche gli altri). */
  function filtra(voci, f) {
    const tuttiTipi = TIPI.every(t => f.tipi.has(t));
    return voci.filter(v => f.materie.has(v.m) && (tuttiTipi || f.tipi.has(v.a)) && (!f.cliente || !v.c || v.c.includes(f.cliente)))
      .map(v => (f.cliente && !v.c ? { ...v, cat_ignote: true } : v));
  }

  function conta(voci) {
    const c = { tot: 0, red: 0, iva: 0, lav: 0, loc: 0, alt: 0 }, visti = new Set();
    for (const v of voci) {
      const k = v.d + '|' + v.k;
      if (visti.has(k)) continue;
      visti.add(k);
      c.tot++;
      if (v.m in c) c[v.m]++;
    }
    return c;
  }

  /* Le prossime n scadenze dello studio da oggi in poi (Home e Cruscotto). */
  function prossime(studio, oggi, n) {
    const da = iso(oggi);
    return studio.filter(v => v.d >= da).sort((a, b) => a.d.localeCompare(b.d) || a.t.localeCompare(b.t)).slice(0, n);
  }

  return { MESI, MATERIE, TIPI, iso, festivi, lavorativo, espandi, unisci, filtra, conta, prossime, linkScheda };
})();
if (typeof module !== 'undefined') module.exports = SDZ;
