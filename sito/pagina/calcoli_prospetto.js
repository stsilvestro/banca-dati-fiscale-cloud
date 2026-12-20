/* Prospetto comune dei Calcoli dello studio (funzione pura, nessun accesso alla pagina).
   Ogni strumento fornisce i contenuti; qui si costruisce l'HTML che la pagina stampa con la stampa del browser
   («Salva come PDF»): pagina per il cliente, dettaglio tecnico, nota finale.
   Prove: node --test scripts/test_calcoli_prospetto.mjs */
const CDP = (() => {
  const NOTA = 'Calcolo indicativo, da verificare dal professionista sul caso concreto.';
  const esc = s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  const righe = s => esc(String(s ?? '').trim()).replace(/\r?\n/g, '<br>');
  const data = iso => { const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || ''); return m ? `${m[3]}/${m[2]}/${m[1]}` : esc(iso); };
  const lista = (tag, voci, f = esc) => voci && voci.length ? `<${tag}>${voci.map(v => `<li>${f(v)}</li>`).join('')}</${tag}>` : '';

  function prospettoHTML(p) {
    const e = p.esito || {}, t = p.tecnico || {};
    const studio = String(p.studio || '').trim();
    const cliente = String(p.cliente || '').trim();
    const norma = n => /^https:\/\//.test(n.url || '') ? `<a href="${esc(n.url)}">${esc(n.testo)}</a>` : esc(n.testo);
    const tabella = x => `${esc(x.nome)} — ${esc(x.fonte)}${x.aggiornato ? `, aggiornata al ${data(x.aggiornato)}` : ''}`;
    return `<article class="cdp">`
      + (studio ? `<header class="cdp-studio">${righe(studio)}</header>` : '')
      + `<h1>${esc(p.titolo)}</h1>`
      + `<p class="cdp-meta">${cliente ? `Riferimento: ${esc(cliente)} · ` : ''}Prospetto del ${data(p.data)}</p>`
      + `<section class="cdp-cliente">`
      + `<h2>Risultato</h2><p class="cdp-ris">${righe(e.risultato)}</p>`
      + (p.avvisi && p.avvisi.length ? `<div class="cdp-avvisi">${lista('ul', p.avvisi)}</div>` : '')
      + (e.cosaFare && e.cosaFare.length ? `<h2>Cosa fare</h2>${lista('ul', e.cosaFare)}` : '')
      + (e.spiegazione ? `<h2>In breve</h2><p>${righe(e.spiegazione)}</p>` : '')
      + `</section>`
      + `<section class="cdp-tecnico"><h2>Dettaglio tecnico</h2>`
      + (t.dati && t.dati.length ? `<h3>Dati inseriti</h3><table>${t.dati.map(([k, v]) => `<tr><th>${esc(k)}</th><td>${esc(v)}</td></tr>`).join('')}</table>` : '')
      + (t.tabelle && t.tabelle.length ? `<h3>Tabelle usate</h3>${lista('ul', t.tabelle, tabella)}` : '')
      + (t.passaggi && t.passaggi.length ? `<h3>Calcolo</h3>${lista('ol', t.passaggi)}` : '')
      + (t.norme && t.norme.length ? `<h3>Norme</h3>${lista('ul', t.norme, norma)}` : '')
      + `</section>`
      + `<p class="cdp-nota">${NOTA}</p></article>`;
  }

  return { NOTA, prospettoHTML };
})();
if (typeof module !== 'undefined') module.exports = CDP;
