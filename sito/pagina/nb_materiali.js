/* Materiali NotebookLM su richiesta (funzioni pure, nessun accesso alla pagina).
   Prove: node --test scripts/test_nb_materiali.mjs
   Lo stesso codice è incollato nella pagina claude.ai tra i commenti NBM inizio / NBM fine.
   Argomenti dei tool: schemi del connettore «ExtendLM Gemini Notebook» (generate_*), letti il 21/12/2026. */
const NBM = (() => {
  const MESI = ['gennaio', 'febbraio', 'marzo', 'aprile', 'maggio', 'giugno', 'luglio', 'agosto', 'settembre', 'ottobre', 'novembre', 'dicembre'];
  const MAX = 100000;
  const NOTA = '\n\n[testo troncato]';
  const REGOLE = 'Usa solo le fonti del taccuino. Cita le norme e la prassi presenti nelle fonti con i loro estremi; non inventare riferimenti, importi o date. Scrivi in italiano, per uno studio di commercialisti.';

  const MATERIALI = [
    { k: 'report', nome: 'Report', tool: 'generate_report', opz: { format: 'notebooks_artifact_type_briefing_doc' }, prompt: 'Prepara un documento di sintesi del tema: quadro normativo, punti chiave, adempimenti e casi pratici.' },
    { k: 'slide', nome: 'Presentazione', tool: 'generate_slide_deck', opz: { format: 'detailed_deck', length: 'default' }, prompt: 'Prepara una presentazione chiara del tema, con una slide per ogni punto chiave.' },
    { k: 'mappa', nome: 'Mappa mentale', tool: 'generate_mind_map', opz: {}, prompt: 'Organizza il tema in una mappa mentale: norme, condizioni, eccezioni e adempimenti.' },
    { k: 'audio', nome: 'Audio', tool: 'generate_audio_overview', opz: { format: 'deep_dive', length: 'default' }, prompt: 'Spiega il tema in un dialogo approfondito, con esempi pratici.' },
    { k: 'video', nome: 'Video', tool: 'generate_video_overview', opz: { format: 'explainer', visual_style: 'auto_select' }, prompt: 'Spiega il tema in un video esplicativo, passo per passo.' },
    { k: 'info', nome: 'Infografica', tool: 'generate_infographic', opz: { orientation: 'portrait', visual_style: 'professional', detail_level: 'standard' }, prompt: 'Riassumi il tema in un\'infografica: requisiti, scadenze, importi e riferimenti normativi.' },
    { k: 'tabella', nome: 'Tabella dati', tool: 'generate_data_table', opz: {}, prompt: 'Riporta in tabella i dati del tema: riferimenti normativi, condizioni, importi, scadenze.' },
    { k: 'flash', nome: 'Flashcard', tool: 'generate_flashcards', opz: { count: 'standard', difficulty: 'medium' }, prompt: 'Prepara flashcard per ripassare i punti chiave del tema.' },
    { k: 'quiz', nome: 'Quiz', tool: 'generate_quiz', opz: { count: 'standard', difficulty: 'medium' }, prompt: 'Prepara un quiz per verificare la comprensione del tema.' },
  ];

  function titoloTaccuino(tipo, data) {
    const d = data instanceof Date ? data : new Date();
    return (tipo === 'articoli' ? 'Articoli' : 'Quesiti') + ' – ' + MESI[d.getMonth()] + ' ' + d.getFullYear();
  }

  function testoFonte(o) {
    o = o || {};
    const p = [];
    if (o.titolo) p.push(String(o.titolo));
    if (o.domanda) p.push('DOMANDA: ' + String(o.domanda));
    if (o.risposta) p.push('RISPOSTA:\n' + String(o.risposta));
    if (o.testo) p.push(String(o.testo));
    const F = (Array.isArray(o.fonti) ? o.fonti : []).filter(f => f && (f.titolo || f.url));
    if (F.length) p.push('ATTI E FONTI CITATI:\n' + F.map(f => '- ' + String(f.titolo || f.url) + (f.url && f.titolo ? ' — ' + String(f.url) : '')).join('\n'));
    const t = p.join('\n\n');
    if (t.length <= MAX) return { testo: t, troncato: false };
    return { testo: t.slice(0, MAX - NOTA.length) + NOTA, troncato: true };
  }

  function h32(s, seme) {
    let h = seme >>> 0;
    for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619) >>> 0; }
    return ('0000000' + h.toString(16)).slice(-8);
  }
  function chiave(base, k) {
    const s = String(base) + '|' + String(k);
    return 'bdf-nb-' + h32(s, 2166136261) + h32(s, 3735928559) + '-' + String(k).replace(/[^!-~]/g, '').slice(0, 40);
  }

  function argomenti(k, c) {
    const m = MATERIALI.find(x => x.k === k);
    if (!m) throw new Error('Materiale sconosciuto: ' + k);
    return {
      tool: m.tool,
      input: Object.assign({
        extension_connection: c.conn, auth_user_id: String(c.user), notebook_id: c.notebook,
        source_ids: [c.source], language: 'it', prompt: m.prompt + ' ' + REGOLE,
        idempotency_key: chiave(c.base, k),
      }, m.opz),
    };
  }

  function esito(e) {
    const t = e == null ? '' : typeof e === 'string' ? e : [e.code, e.message, e.error, e.status].filter(Boolean).map(String).join(' ');
    if (/extension_disconnected|extension_unavailable|disconness|scollegat/i.test(t))
      return { stato: 'scollegata', msg: 'Apri il browser con l\'estensione ExtendLM, controlla l\'accesso a NotebookLM e riprova.' };
    if (/quota|limit|(^|[^a-z])rate([^a-z]|$)|\b429\b|exhausted/i.test(t))
      return { stato: 'limite', msg: 'non avviato: limite di NotebookLM raggiunto' };
    return { stato: 'errore', msg: 'non avviato: errore' + (t ? ' (' + t.slice(0, 200) + ')' : '') };
  }

  /* Identificativo di un articolo del sito, come lo accetta leggi_articolo del connettore; '' se non valido.
     I nomi degli articoli dello studio arrivano a circa 180 caratteri: non vanno accorciati. */
  function idArticolo(s) {
    const id = String(s == null ? '' : s).trim();
    return /^studio:[a-z0-9-]{1,300}$/.test(id) || /^rivista:\d{4}-\d{2}-\d{2}:[1-9]\d{0,3}$/.test(id) ? id : '';
  }

  /* Risposta di leggi_articolo: {titolo, testo} oppure {errore} quando il connettore non ha trovato l'articolo. */
  function letturaArticolo(t) {
    t = String(t == null ? '' : t);
    if (!t.trim()) return { errore: 'Articolo non trovato' };
    if (/^\s*(Articolo non trovato|Identificativo non valido|Errore della banca dati)/.test(t)) return { errore: t.trim().split('\n')[0].slice(0, 200) };
    const m = t.match(/^TITOLO:\s*(.+)$/m);
    return { titolo: (m ? m[1] : t.split('\n').find(x => x.trim()) || 'Articolo').trim().slice(0, 200), testo: t };
  }

  return { MATERIALI, titoloTaccuino, testoFonte, chiave, argomenti, esito, idArticolo, letturaArticolo };
})();
if (typeof globalThis !== 'undefined') globalThis.NBM = NBM;
if (typeof module !== 'undefined') module.exports = NBM;
