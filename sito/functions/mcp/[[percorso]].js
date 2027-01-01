// Connettore MCP della banca dati (da aggiungere tra i connettori personalizzati di claude.ai).
// Indirizzo: https://banca-dati-studio.pages.dev/mcp
// Accesso: la chiave segreta MCP_CHIAVE (segreto del progetto Cloudflare Pages, copiato dal secret GitHub MCP_CHIAVE)
//   va inviata nell'intestazione "Authorization: Bearer <chiave>" oppure "X-API-Key: <chiave>";
//   in alternativa nell'indirizzo, https://banca-dati-studio.pages.dev/mcp/<chiave>.
// Dati: l'indice a piccoli pezzi in /mcp-dati/ preparato da scripts/mcp_indice.py e letto con env.ASSETS
//   (i file restano protetti dalla password del sito per chi li apre dal browser).
// Protocollo: MCP su HTTP (JSON-RPC 2.0, risposte application/json, senza sessione).

const VERSIONI = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"];
const PEZZI_I = 4096, PEZZI_M = 256, PEZZI_T = 4096, TRONCA = 7;
const MAX_TESTO = 40000;
const VUOTE = new Set(`a ad al alla alle allo agli ai anche che chi ci con da dal dalla dalle dallo dagli dai
de dei del della delle dello degli di e ed fra gli i il in la le lo ma ne nei nel nella nelle nello negli
non o per piu poi quale quali quando se si sia sono su sul sulla sulle sullo sugli sui tra un una uno
art artt comma commi n nr lett`.split(/\s+/));

const ISTRUZIONI = `Banca dati fiscale dello studio: oltre 30.000 atti tra prassi (Agenzia delle Entrate, INPS solo gestioni artigiani e commercianti, autonomi e Gestione separata, MEF), normativa vigente da Normattiva, atti locali (delibere comunali dagli elenchi MEF), schede operative e guide.
Usa cerca_atti con più formulazioni diverse, poi leggi_atto per leggere i passaggi prima di citarli; per le novità degli ultimi due mesi usa cerca_notizie. Per il testo di un articolo del sito (dello studio o del Quotidiano) usa leggi_articolo. Per un codice tributo F24 o una causale INPS (descrizione, modello, uso a debito o in compensazione, risoluzioni) usa cerca_codice_tributo: cita la tabella ufficiale e la sua data; se un codice non compare nelle tabelle consultate, non significa che sia soppresso o inesistente. elenco_bandi serve al programma dello studio (elenco completo con formato json); per cercare un bando usa la pagina Bandi del sito. Cita tipo, numero, data e link ufficiale.
Regole dello studio: distingui la norma (vincolante) dalla prassi (orientamento dell'amministrazione, che non vincola contribuente e giudice; una risposta a interpello vale per il caso dell'istante). Se una norma o un atto risulta abrogato, sostituito o superato da atti più recenti, dillo esplicitamente e indica da cosa. I risultati della categoria "Documenti dello studio" sono materiale interno caricato dallo studio: citali come "Documento dello studio", mai come norma o prassi. Se la banca dati non contiene la risposta, dillo e non inventare riferimenti. Le risposte vanno verificate dal professionista sul caso concreto.`;

const STRUMENTI = [
  {
    name: "cerca_atti",
    title: "Cerca negli atti della banca dati",
    description: "Cerca negli atti della banca dati fiscale dello studio per parole (titolo, oggetto, estremi e inizio del testo). Restituisce fino a 20 atti con id, tipo, numero, data, titolo, sintesi e link ufficiale. Le parole sono tutte richieste; se nessun atto le contiene tutte, si mostrano quelli che ne contengono di più. Per gli estremi scrivi numero e anno (es. \"circolare 9 2026\", \"risposta 274 2025\", \"art 16 bis tuir\").",
    inputSchema: {
      type: "object",
      properties: {
        parole: { type: "string", description: "Parole da cercare, in italiano" },
        categoria: { type: "string", enum: ["Prassi", "Normativa", "Atti locali", "Schede operative", "Guide operative", "Documenti dello studio"], description: "Facoltativo: solo questa categoria" },
        tipo: { type: "string", description: "Facoltativo: tipo di atto o parte del nome (es. Circolare, Risposta a interpello, Circolare INPS, D.Lgs., Risoluzione)" },
        anno_da: { type: "integer", description: "Facoltativo: anno minimo" },
        anno_a: { type: "integer", description: "Facoltativo: anno massimo" },
        n: { type: "integer", minimum: 1, maximum: 20, description: "Quanti risultati (predefinito 10)" },
        formato: { type: "string", enum: ["testo", "json"], description: "Facoltativo: \"json\" per avere i dati strutturati (lo usa la pagina della banca dati); predefinito testo" },
      },
      required: ["parole"],
    },
    annotations: { readOnlyHint: true, openWorldHint: false },
  },
  {
    name: "leggi_atto",
    title: "Leggi il testo di un atto",
    description: "Restituisce estremi e testo di un atto della banca dati, dato l'id trovato con cerca_atti (es. d15750). I testi lunghi arrivano a pezzi: per continuare ripeti la chiamata con il valore 'da' indicato in fondo alla risposta. Per un articolo di una legge lunga usa 'trova' (es. trova \"art. 16-bis\").",
    inputSchema: {
      type: "object",
      properties: {
        id: { type: "string", description: "Id dell'atto, es. d15750" },
        da: { type: "string", description: "Facoltativo: punto da cui continuare, come indicato nella risposta precedente" },
        trova: { type: "string", description: "Facoltativo: restituisce solo le sezioni che contengono queste parole (es. \"16-bis\" per un articolo di una legge lunga come il TUIR)" },
        formato: { type: "string", enum: ["testo", "json"], description: "Facoltativo: \"json\" per avere i dati strutturati (lo usa la pagina della banca dati); predefinito testo" },
      },
      required: ["id"],
    },
    annotations: { readOnlyHint: true, openWorldHint: false },
  },
  {
    name: "cerca_notizie",
    title: "Cerca nelle notizie recenti",
    description: "Cerca nelle notizie fiscali degli ultimi due mesi circa (quotidiani e portali fiscali, Gazzetta Ufficiale): restituisce fino a 20 notizie con id, data, testata, titolo, sintesi e link, le più pertinenti e recenti prima.",
    inputSchema: {
      type: "object",
      properties: {
        parole: { type: "string", description: "Parole da cercare (vuoto: le più recenti)" },
        giorni: { type: "integer", minimum: 1, description: "Facoltativo: solo le notizie degli ultimi N giorni" },
        testata: { type: "string", description: "Facoltativo: testata o parte del nome (es. FiscoOggi, Gazzetta Ufficiale)" },
        n: { type: "integer", minimum: 1, maximum: 20, description: "Quante notizie (predefinito 10)" },
        salta: { type: "integer", minimum: 0, description: "Facoltativo: quante notizie saltare, per leggere le successive" },
        formato: { type: "string", enum: ["testo", "json"], description: "Facoltativo: \"json\" per avere i dati strutturati (lo usa la pagina della banca dati); predefinito testo" },
      },
      required: ["parole"],
    },
    annotations: { readOnlyHint: true, openWorldHint: false },
  },
  {
    name: "cerca_codice_tributo",
    title: "Cerca un codice tributo F24",
    description: "Cerca nei codici tributo F24 e nelle causali INPS: tabelle ufficiali dell'Agenzia delle Entrate scaricate ogni notte (erariali e regionali, F24 ELIDE, controlli 36-bis, IMU e tributi locali, causali INPS, F24 Accise, F24 EP, causali delle casse di previdenza e di altri enti come Cassa Forense, Inarcassa, CNPADC ed ENPALS) più le risoluzioni dell'archivio che li istituiscono o li modificano. Con uno o più codici (es. \"1040\", \"111E\", \"DM10\") restituisce per ognuno la descrizione ufficiale, il modello F24, l'uso (a debito o in compensazione), le note (es. soppressione) e le risoluzioni; con delle parole (es. \"ravvedimento IRAP\") restituisce i codici più pertinenti. Non comprende le tabelle di altre casse ed enti.",
    inputSchema: {
      type: "object",
      properties: {
        cerca: { type: "string", description: "Uno o più codici separati da spazi o virgole (al massimo 5), oppure parole della descrizione" },
        n: { type: "integer", minimum: 1, maximum: 20, description: "Per la ricerca per parole: quanti codici (predefinito 10)" },
        formato: { type: "string", enum: ["testo", "json"], description: "Facoltativo: \"json\" restituisce {aggiornato, testo} (lo usa la pagina della banca dati); predefinito testo" },
      },
      required: ["cerca"],
    },
    annotations: { readOnlyHint: true, openWorldHint: false },
  },
  {
    name: "elenco_bandi",
    title: "Elenco dei bandi aperti",
    description: "Bandi e incentivi pubblici aperti o di prossima apertura (open data incentivi.gov.it, aggiornati ogni notte). Senza formato dice solo quanti sono e la data dei dati; con formato \"json\" restituisce l'elenco completo (circa 1 MB), che serve al programma dello studio per scegliere i bandi dei clienti sul proprio computer. Per cercare un bando con parole usare la pagina Bandi del sito.",
    inputSchema: {
      type: "object",
      properties: {
        formato: { type: "string", enum: ["testo", "json"], description: "Facoltativo: \"json\" restituisce l'elenco completo; predefinito testo (solo il numero dei bandi)" },
      },
    },
    annotations: { readOnlyHint: true, openWorldHint: false },
  },
  {
    name: "leggi_articolo",
    title: "Leggi un articolo del sito",
    description: "Legge il testo di un articolo del sito: un articolo dello studio (id \"studio:<nome-file>\") oppure un articolo di un'uscita del Quotidiano dello Studio (id \"rivista:<AAAA-MM-GG>:<numero>\", numero da 1). Restituisce titolo, rubrica e data se ci sono, il testo in chiaro e le fonti con i link.",
    inputSchema: {
      type: "object",
      properties: {
        id: { type: "string", description: "Identificativo: studio:<nome-file> oppure rivista:<AAAA-MM-GG>:<numero>" },
      },
      required: ["id"],
    },
    annotations: { readOnlyHint: true, openWorldHint: false },
  },
];

function fnv(s) {
  let h = 0x811c9dc5;
  for (const b of new TextEncoder().encode(s)) { h ^= b; h = Math.imul(h, 0x01000193) >>> 0; }
  return h >>> 0;
}
const norm = (s) => String(s || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
function parole(s) {
  const out = [];
  for (const w of norm(s).match(/[a-z0-9]+/g) || []) {
    if (VUOTE.has(w) || (w.length < 2 && !/^\d+$/.test(w))) continue;
    const t = /^\d+$/.test(w) ? w : w.slice(0, TRONCA);
    if (!out.includes(t)) out.push(t);
  }
  return out.slice(0, 8);
}

async function dati(env, base, percorso) {
  const r = await env.ASSETS.fetch(new URL("/mcp-dati/" + percorso, base));
  if (!r.ok) return null;
  return r.json();
}
const pad = (n, l) => String(n).padStart(l, "0");
// documenti caricati dallo studio (scripts/documenti_studio.py): ogni risultato lo dice, anche a chi non legge ISTRUZIONI
const STUDIO = "Documenti dello studio";
const AVVISO_STUDIO = "Materiale interno dello studio: non è norma né prassi";
const avviso = (m) => (m && m.cat === STUDIO ? AVVISO_STUDIO : "");

async function cercaAtti(env, base, a) {
  const P = parole(a.parole);
  if (!P.length) return "Scrivi almeno una parola significativa da cercare.";
  const [info, ...liste] = await Promise.all([dati(env, base, "info.json"), ...P.map(w => dati(env, base, `i/${pad(fnv(w) % PEZZI_I, 4)}.json`))]);
  if (!info) throw new Error("indice non disponibile");
  const catOk = a.categoria ? info.categorie.indexOf(a.categoria) : -1;
  const tipoQ = a.tipo ? norm(a.tipo) : "";
  const tipiOk = tipoQ ? new Set(info.tipi.map((t, i) => norm(t).includes(tipoQ) ? i : -1).filter(i => i >= 0)) : null;
  const N = info.atti || 26000, doc = new Map();
  P.forEach((w, j) => {
    const post = (liste[j] && liste[j][w]) || [];
    const idf = Math.log(1 + N / (post.length || 1));
    for (const s of post) {
      const [id, p, c, y, t] = s.split(",");
      if (a.categoria && +c !== catOk) continue;
      if (tipiOk && !tipiOk.has(+t)) continue;
      if (a.anno_da && (+y || 0) < a.anno_da) continue;
      if (a.anno_a && (+y || 9999) > a.anno_a) continue;
      let d = doc.get(id); if (!d) doc.set(id, d = { id, sc: 0, hit: 0, y: +y });
      d.sc += +p * idf; d.hit++;
    }
  });
  const n = Math.min(Math.max(+a.n || 10, 1), 20);
  for (const d of doc.values()) d.sc *= 1 + Math.max(0, (d.y || 2000) - 2000) / 100; // a parità, gli atti più recenti prima
  const ord = [...doc.values()].sort((x, y) => y.hit - x.hit || y.sc - x.sc || y.y - x.y);
  const tutti = ord.filter(d => d.hit === P.length).length;
  const top = ord.slice(0, n);
  const J = a.formato === "json";
  if (!top.length && J) return JSON.stringify({ aggiornato: info.aggiornato || "", trovati: 0, atti: [] });
  if (!top.length) return `Nessun atto trovato per «${a.parole}»${a.categoria || a.tipo || a.anno_da || a.anno_a ? " con questi filtri" : ""}. Prova altre parole o sinonimi.`;
  const blocchi = [...new Set(top.map(d => fnv(d.id) % PEZZI_M))];
  const M = Object.assign({}, ...(await Promise.all(blocchi.map(b => dati(env, base, `m/${pad(b, 3)}.json`)))).filter(Boolean));
  if (J) return JSON.stringify({ aggiornato: info.aggiornato || "", trovati: doc.size, tutte_le_parole: tutti,
    atti: top.map(d => ({ id: d.id, ...(M[d.id] || {}), ...(avviso(M[d.id]) ? { avviso: AVVISO_STUDIO } : {}) })) });
  const righe = top.map((d, i) => {
    const m = M[d.id] || {};
    const estremi = [m.tipo, m.num && `n. ${m.num}`, m.data].filter(Boolean).join(" · ");
    return `${i + 1}. [${d.id}] ${m.titolo || "(senza titolo)"}\n   ${estremi}${m.cat ? " · " + m.cat : ""}${avviso(m) ? "\n   " + AVVISO_STUDIO : ""}${m.rif ? "\n   Riferimenti: " + m.rif : ""}${m.sintesi ? "\n   " + String(m.sintesi).slice(0, 400) : ""}${m.url ? "\n   Link: " + m.url : ""}`;
  });
  const nota = tutti ? `${tutti} atti contengono tutte le parole` : `Nessun atto contiene tutte le parole: mostro quelli che ne contengono di più`;
  return `Ricerca «${a.parole}»: ${nota} (${doc.size} trovati in tutto). Banca dati aggiornata al ${info.aggiornato || "—"}.\n\n${righe.join("\n\n")}\n\nPer leggere un atto usa leggi_atto con il suo id.`;
}

async function leggiAtto(env, base, a) {
  const id = String(a.id || "").trim();
  if (!/^[A-Za-z0-9_-]{1,40}$/.test(id)) return "Id non valido: usa l'id restituito da cerca_atti (es. d15750).";
  const [M, T] = await Promise.all([dati(env, base, `m/${pad(fnv(id) % PEZZI_M, 3)}.json`), dati(env, base, `t/${pad(fnv(id) % PEZZI_T, 4)}.json`)]);
  const m = M && M[id];
  if (!m) return a.formato === "json" ? JSON.stringify({ id, errore: "atto non trovato" }) : `Nessun atto con id ${id} nella banca dati.`;
  const J = a.formato === "json";
  if (a.trova) {
    const W = norm(a.trova).split(/[^a-z0-9-]+/).filter(w => w && !VUOTE.has(w));
    let tutte = T && T[id];
    if (typeof tutte === "number") tutte = (await Promise.all(Array.from({ length: Math.min(tutte, 40) }, (_, j) => dati(env, base, `t/x/${id}-${j}.json`)))).flat().filter(Boolean);
    const sel = [], selS = [];
    let tot = 0;
    const L = Array.isArray(tutte) ? tutte : [];
    // se si cerca un articolo («64», «art. 64», «16-bis»), prima tutte le parti delle sezioni con quell'etichetta
    // («Art. 64.», «Allegato, art. 64», «art. 64 [parte 3/8]»), poi le altre sezioni che contengono le parole
    const qa = norm(a.trova).trim().match(/^(?:art(?:icolo|t)?\.?\s*)?(\d+(?:[\s-]?[a-z]+)?)\.?$/);
    const numArt = qa ? qa[1].replace(/\s+/, "-") : "";
    const etArt = (x) => { const m2 = norm(String(x[0] || "")).replace(/\s*\[parte \d+\/\d+\]\s*$/, "").match(/(?:^|[\s,])art\.?\s*([\w-]+)\.?$/); return m2 ? m2[1].replace(/^0+(?=\d)/, "") : ""; };
    const prese = new Set();
    const prendi = (x, k) => { const t = String(x[1]); if (tot + t.length > MAX_TESTO) return false; prese.add(k); sel.push((x[0] ? `[${x[0]}]\n` : "") + t); selS.push([String(x[0] || ""), t]); tot += t.length; return true; };
    let pieno = false;
    if (numArt) {
      // stesso numero in più punti (art. 2 del decreto e art. 2 del testo unico allegato): prima il più breve,
      // così un articolo lunghissimo non toglie posto a quello cercato
      const gruppi = new Map();
      L.forEach((x, k) => { if (etArt(x) !== numArt) return; const g = String(x[0] || "").replace(/\s*\[parte \d+\/\d+\]\s*$/, "");
        if (!gruppi.has(g)) gruppi.set(g, { k: [], n: 0 }); const G = gruppi.get(g); G.k.push(k); G.n += String(x[1]).length; });
      for (const G of [...gruppi.values()].sort((p, q) => p.n - q.n)) for (const k of G.k) if (!pieno) pieno = !prendi(L[k], k);
    }
    for (let k = 0; k < L.length && !pieno; k++) {
      if (prese.has(k)) continue;
      const n = norm(String(L[k][1]));
      if (W.length && W.every(w => n.includes(w))) pieno = !prendi(L[k], k);
    }
    const testa = `[${id}] ${m.titolo || ""}\n${[m.tipo, m.num && `n. ${m.num}`, m.data].filter(Boolean).join(" · ")}${avviso(m) ? "\n" + AVVISO_STUDIO : ""}${m.url ? "\nLink ufficiale: " + m.url : ""}`;
    if (J) return JSON.stringify({ id, ...m, ...(avviso(m) ? { avviso: AVVISO_STUDIO } : {}), trova: a.trova, sezioni: selS });
    return sel.length ? `${testa}\n\nSezioni che contengono «${a.trova}» (${sel.length}):\n\n${sel.join("\n\n---\n\n")}` : `${testa}\n\nNessuna sezione contiene «${a.trova}». Prova un'altra forma (es. \"16-bis\" oppure \"16 bis\") o leggi il testo senza 'trova'.`;
  }
  let [parte, off] = String(a.da || "0.0").split(".").map(x => Math.max(0, parseInt(x, 10) || 0));
  let sez = T && T[id], parti = 1;
  if (typeof sez === "number") { parti = sez; parte = Math.min(parte, parti - 1); sez = await dati(env, base, `t/x/${id}-${parte}.json`); }
  else parte = 0;
  if (J) {
    const out = [];
    let tot = 0, i = 0;
    const L = Array.isArray(sez) ? sez : [];
    const salta = Math.max(0, off | 0);
    for (i = salta; i < L.length; i++) { const t = String(L[i][1]); if (out.length && tot + t.length > MAX_TESTO) break; out.push([String(L[i][0] || ""), t.slice(0, MAX_TESTO)]); tot += t.length; }
    const seg = i < L.length ? `${parte}.${i}` : (parte + 1 < parti ? `${parte + 1}.0` : "");
    return JSON.stringify({ id, ...m, ...(avviso(m) ? { avviso: AVVISO_STUDIO } : {}), sezioni: out, sezioni_totali_parte: L.length, parti, seguito: seg });
  }
  const testo = Array.isArray(sez) ? sez.map(x => String(x[1])).join("\n\n") : "";
  const pezzo = testo.slice(off, off + MAX_TESTO);
  let seguito = "";
  if (off + MAX_TESTO < testo.length) seguito = `${parte}.${off + MAX_TESTO}`;
  else if (parte + 1 < parti) seguito = `${parte + 1}.0`;
  const testa = [`[${id}] ${m.titolo || ""}`, [m.tipo, m.num && `n. ${m.num}`, m.data, m.cat].filter(Boolean).join(" · "), avviso(m), m.rif && `Riferimenti: ${m.rif}`, m.url && `Link ufficiale: ${m.url}`].filter(Boolean).join("\n");
  return `${testa}\n\n${pezzo || (m.url ? "(testo non presente nella banca dati: apri il link ufficiale)" : "(testo non ancora presente nella banca dati)")}${seguito ? `\n\n[Il testo continua: richiama leggi_atto con id "${id}" e da "${seguito}"]` : ""}`;
}

async function cercaNotizie(env, base, a) {
  const nz = await dati(env, base, "notizie.json");
  if (!nz) throw new Error("notizie non disponibili");
  const P = parole(a.parole || ""), tq = a.testata ? norm(a.testata) : "";
  let da = "";
  if (a.giorni) { const d = new Date(Date.now() - (Math.max(1, +a.giorni) - 1) * 864e5); da = d.toISOString().slice(0, 10); }
  const hits = [];
  for (const r of nz.n || []) {
    const [id, data, testata, titolo, sintesi] = r;
    if (da && String(data) < da) continue;
    if (tq && !norm(testata).includes(tq)) continue;
    let sc = 0;
    if (P.length) { const t = norm(titolo), h = t + " " + norm(sintesi); for (const w of P) { if (t.includes(w)) sc += 3; else if (h.includes(w)) sc += 1; } if (!sc) continue; }
    hits.push([sc, r]);
  }
  hits.sort((x, y) => y[0] - x[0] || String(y[1][1]).localeCompare(String(x[1][1])));
  const n = Math.min(Math.max(+a.n || 10, 1), 20), salta = Math.max(0, Math.floor(+a.salta) || 0);
  const top = hits.slice(salta, salta + n).map(([, r]) => ({ id: r[0], data: r[1], testata: r[2], titolo: r[3], sintesi: r[4], url: r[5] }));
  if (a.formato === "json") return JSON.stringify({ aggiornato: nz.aggiornato || "", giorni: nz.giorni || 0, trovate: hits.length, ...(salta ? { salta } : {}), notizie: top });
  if (!top.length) return `Nessuna notizia trovata per «${a.parole || ""}» (notizie degli ultimi ${nz.giorni || "—"} giorni, aggiornate al ${nz.aggiornato || "—"}).`;
  return `Notizie per «${a.parole || ""}»: ${hits.length} trovate (ultimi ${nz.giorni || "—"} giorni, aggiornate al ${nz.aggiornato || "—"}).\n\n` +
    top.map((x, i) => `${i + 1}. [${x.id}] ${x.titolo}\n   ${x.testata} · ${x.data}${x.sintesi ? "\n   " + x.sintesi : ""}${x.url ? "\n   Link: " + x.url : ""}`).join("\n\n");
}

// codici tributo F24: file preparati da scripts/mcp_indice.py (codici_connettore) in /mcp-dati/ct/
const CT_NOMI = { erel: "erariali e regionali", elide: "F24 ELIDE", "36bis": "controlli 36-bis/36-ter", locali: "IMU e tributi locali",
  inps: "causali INPS", accise: "F24 Accise", ep: "F24 EP", casse: "casse e altri enti previdenziali" };
const CT_ORDINARI = ["F24", "F24 ELIDE", "F24 sezione INPS"];
const CT_FUORI = "Non sono comprese INAIL (premi con numero di riferimento e causale «P»), INPDAP, i Consigli provinciali dei Consulenti del Lavoro, i fondi pensione del Trentino-Alto Adige e le casse non presenti nelle tabelle dell'Agenzia.";
function ctUso(m) {
  const s = String(m || "").replace(/\s+/g, ""), b = s.replace(/\(C\)/i, "");
  const t = { D: "solo per versare importi a debito", R: "solo per usare crediti in compensazione", E: "sia per versare importi a debito sia per usare crediti in compensazione" }[b];
  return (t || (s ? "modalità di utilizzo " + s : "")) + (/\(C\)/i.test(s) ? " (solo presso l'agente della riscossione competente)" : "");
}
const ctUguale = (x) => norm(x).replace(/[^a-z0-9]+/g, "");
function ctAvvertenza(info) {
  const T = info.tabelle || {}, mancano = (info.attese || Object.keys(CT_NOMI)).filter(k => !T[k]).map(k => CT_NOMI[k] || k);
  const letta = Object.values(T).map(t => t.letta).filter(Boolean).sort().pop() || info.agg || "—";
  return `Fonte: tabelle ufficiali dell'Agenzia delle Entrate lette il ${letta} e risoluzioni dell'archivio (elenco aggiornato al ${info.agg || "—"}). ${CT_FUORI} ` +
    `Se un codice non compare, non vuol dire che sia soppresso o inesistente: verifica sulla tabella dell'Agenzia.` +
    (mancano.length ? `\nOggi non è stato possibile leggere: ${mancano.join(", ")}.` : "");
}
function ctVoce(info, c, v) {
  const T = info.tabelle || {}, righe = [`Codice ${c}: ${v.n || "(senza denominazione)"}`];
  if (v.u && v.u.length) {
    righe.push("Tabelle ufficiali:");
    for (const u of v.u) {
      const t = T[u[0]] || {}, mo = t.modello || "", uso = ctUso(u[2]);
      righe.push(`- ${mo ? "Modello " + mo + " · " : ""}tabella «${t.nome || CT_NOMI[u[0]] || u[0]}»${t.data ? ` (aggiornamento del ${t.data})` : ""}${u[1] ? " · " + u[1] : ""}${uso ? " · si usa " + uso : ""}` +
        (u[3] && ctUguale(u[3]) !== ctUguale(v.n) ? `\n  Descrizione in questa tabella: ${u[3]}` : "") +
        (u[4] ? `\n  Nota della tabella: ${u[4]}` : "") + (t.pagina ? `\n  Pagina dell'Agenzia: ${t.pagina}` : ""));
    }
    const mod = [...new Set(v.u.map(u => (T[u[0]] || {}).modello).filter(Boolean))];
    if (mod.length && !mod.some(m => CT_ORDINARI.includes(m)))
      righe.push(`Fra le tabelle consultate compare solo in quella del modello ${mod.join(", ")}: verifica prima di usarlo in un altro modello.`);
  } else righe.push("Non compare nelle tabelle ufficiali consultate: la denominazione viene dalle risoluzioni. Verifica sulla tabella dell'Agenzia.");
  if (v.r && v.r.length) {
    righe.push(`Risoluzioni che lo citano (dalla più recente${v.rt > v.r.length ? `, le prime ${v.r.length} delle ${v.rt}` : ""}):`);
    for (const [id, num, data, titolo, url, den] of v.r)
      righe.push(`- [${id}] Ris. n. ${num || "—"} del ${data || "—"}${titolo ? " · " + titolo : ""}${den && ctUguale(den) !== ctUguale(v.n) ? `\n  Denominazione nella risoluzione: ${den}` : ""}${url ? "\n  Link: " + url : ""}`);
  }
  return righe.join("\n");
}
const ctPezzi = (info) => { const [c = 64, i = 512, n = 64] = info.pezzi || []; return { c, i, n }; };
const CT_MAX = 5, ctForma = (t) => /^[0-9a-z]{2,6}$/i.test(t);
// schede dei codici richiesti: [testo delle schede trovate, codici non trovati]
async function ctSchede(env, base, info, cand) {
  const K = ctPezzi(info);
  const V = Object.assign({}, ...(await Promise.all([...new Set(cand.map(c => `ct/c/${pad(fnv(c) % K.c, 2)}.json`))].map(p => dati(env, base, p)))).filter(Boolean));
  return [cand.filter(c => V[c]).map(c => ctVoce(info, c, V[c])), cand.filter(c => !V[c])];
}
// ricerca per parole nelle descrizioni: testo dell'elenco, oppure "" se nessun codice
async function ctParole(env, base, info, q, n) {
  const P = parole(q);
  if (!P.length) return "";
  const N = info.codici || 5000, K = ctPezzi(info);
  const liste = await Promise.all(P.map(w => dati(env, base, `ct/i/${pad(fnv(w) % K.i, 4)}.json`)));
  const doc = new Map();
  P.forEach((w, j) => {
    const post = (liste[j] && liste[j][w]) || [], idf = Math.log(1 + N / (post.length || 1));
    for (const s of post) {
      const [c, p] = s.split(",");
      let d = doc.get(c); if (!d) doc.set(c, d = { c, sc: 0, hit: 0 });
      d.sc += +p * idf; d.hit++;
    }
  });
  if (!doc.size) return "";
  const top = [...doc.values()].sort((x, y) => y.hit - x.hit || y.sc - x.sc || x.c.localeCompare(y.c)).slice(0, n);
  const B = Object.assign({}, ...(await Promise.all([...new Set(top.map(d => `ct/n/${pad(fnv(d.c) % K.n, 2)}.json`))].map(p => dati(env, base, p)))).filter(Boolean));
  const righe = top.map((d, i) => {
    const [nome, mod = []] = B[d.c] || [];
    return `${i + 1}. ${d.c} — ${nome || "(senza denominazione)"}${mod.length ? " · Modello " + mod.join(", ") : " · solo nelle risoluzioni"}`;
  });
  const tutti = [...doc.values()].filter(d => d.hit === P.length).length;
  return `Codici tributo per «${q}»: ${doc.size} trovati${tutti ? `, ${tutti} con tutte le parole` : ""}. Per i dettagli (tabella, uso, note, risoluzioni) richiama cerca_codice_tributo con il codice.\n\n${righe.join("\n")}`;
}
async function cercaCodiceTributo(env, base, a) {
  const q = String(a.cerca || "").trim(), J = a.formato === "json";
  if (!q) return "Scrivi un codice tributo (es. 1040, 111E, DM10) oppure delle parole della descrizione.";
  const info = await dati(env, base, "ct/info.json");
  if (!info) throw new Error("codici tributo non disponibili");
  const n = Math.min(Math.max(+a.n || 10, 1), 20);
  const tok = q.split(/[\s,;]+/).filter(Boolean);
  const parti = [];
  // un codice ha una cifra, oppure è fra i codici di sole lettere (AF, COLL, RUOL…); «IRAP» o «saldo» sono parole
  const lettere = Array.isArray(info.lettere) ? new Set(info.lettere) : null;
  const codice = (t) => /\d/.test(t) || !lettere || lettere.has(t.toUpperCase());
  if (tok.every(ctForma) && tok.some(codice)) {
    // solo codici: si cercano tutti, e si dice quali non ci sono
    const tutti = [...new Set(tok.map(t => t.toUpperCase()))], cand = tutti.slice(0, CT_MAX), oltre = tutti.slice(CT_MAX);
    const [schede, mancanti] = await ctSchede(env, base, info, cand);
    parti.push(...schede);
    if (mancanti.length) parti.push(`${mancanti.join(", ")} non compare né nelle tabelle ufficiali consultate né nelle risoluzioni dell'archivio.`);
    if (oltre.length) parti.push(`Cerco al massimo 5 codici per volta: ripeti la ricerca per ${oltre.join(", ")}.`);
  } else if (!tok.every(ctForma)) {
    // parole con dentro dei codici: la scheda dei codici che esistono, poi i risultati per parole
    const cand = [...new Set(tok.filter(t => ctForma(t) && /\d/.test(t)).map(t => t.toUpperCase()))].slice(0, CT_MAX);
    if (cand.length) parti.push(...(await ctSchede(env, base, info, cand))[0]);
  }
  if (!(tok.every(ctForma) && tok.some(codice))) {
    const elenco = await ctParole(env, base, info, q, n);
    if (elenco) parti.push(elenco);
    else if (!parti.length) parti.push(parole(q).length ? `Nessun codice trovato per «${q}». Prova altre parole o un sinonimo.` : "Scrivi almeno una parola significativa o un codice.");
  }
  const testo = parti.join("\n\n") + "\n\n" + ctAvvertenza(info);
  return J ? JSON.stringify({ aggiornato: info.agg || "", testo }) : testo;
}

const ENTITA = { amp: "&", lt: "<", gt: ">", quot: '"', "#39": "'", nbsp: " " };
function testoDaHtml(h) {
  return String(h)
    .replace(/<(style|script)\b[\s\S]*?<\/\1>/gi, "")
    .replace(/<(nav|div)\b[^>]*class="(?:barra|testata)"[^>]*>[\s\S]*?<\/\1>/gi, "")
    .replace(/<br\s*\/?>|<\/(p|h[1-6]|li|div|tr)>/gi, "\n")
    .replace(/<[^>]+>/g, "")
    .replace(/&(amp|lt|gt|quot|#39|nbsp);/g, (_, e) => ENTITA[e])
    .replace(/[ \t]+/g, " ").replace(/ *\n */g, "\n").replace(/\n{3,}/g, "\n\n").trim();
}

async function leggiAsset(env, base, percorso) {
  let r = await env.ASSETS.fetch(new URL(percorso, base));
  // Pages può reindirizzare /x.html verso /x: si segue una volta, solo sullo stesso sito
  if (r.status >= 300 && r.status < 400 && r.headers.get("location")) {
    const u = new URL(r.headers.get("location"), new URL(percorso, base));
    if (u.origin !== new URL(base).origin) return null;
    r = await env.ASSETS.fetch(u);
  }
  return r.ok ? r : null;
}

async function leggiArticolo(env, base, a) {
  const id = String(a.id || "").trim();
  const nonValido = `Identificativo non valido: «${id}». Usa studio:<nome-file> oppure rivista:<AAAA-MM-GG>:<numero>.`;
  const nonTrovato = "Articolo non trovato: " + id;
  let m;
  if ((m = id.match(/^studio:([a-z0-9-]+)$/))) {
    const r = await leggiAsset(env, base, "/articoli/" + m[1] + ".html");
    if (!r) return nonTrovato;
    const h = await r.text();
    const titolo = testoDaHtml((h.match(/<title>([\s\S]*?)<\/title>/i) || [])[1] || m[1]);
    const corpo = testoDaHtml((h.match(/<body\b[^>]*>([\s\S]*)<\/body>/i) || [])[1] || h);
    return `TITOLO: ${titolo}\n\n${corpo.slice(0, MAX_TESTO)}`;
  }
  if ((m = id.match(/^rivista:(\d{4}-\d{2}-\d{2}):([1-9]\d{0,3})$/))) {
    const r = await leggiAsset(env, base, "/rivista/" + m[1] + ".json");
    if (!r) return nonTrovato;
    let u; try { u = await r.json(); } catch { return nonTrovato; }
    const art = (u && Array.isArray(u.articoli) ? u.articoli : [])[+m[2] - 1];
    if (!art) return nonTrovato;
    const righe = ["TITOLO: " + String(art.titolo || "")];
    if (art.rubrica) righe.push("RUBRICA: " + String(art.rubrica));
    righe.push("DATA: " + String(u.data || m[1]));
    let t = righe.join("\n") + "\n\n" + String(art.testo || "").slice(0, MAX_TESTO);
    const F = (Array.isArray(art.fonti) ? art.fonti : []).filter(f => f && (f.titolo || f.url));
    if (F.length) t += "\n\nFONTI:\n" + F.map(f => `- ${String(f.titolo || "")}${f.url ? " — " + String(f.url) : ""}`).join("\n");
    return t;
  }
  return nonValido;
}

async function elencoBandi(env, base, a) {
  // solo il numero e la data, letti dall'inizio del file preparato di notte (scripts/mcp_indice.py)
  const r = await env.ASSETS.fetch(new URL("/mcp-dati/bandi.json", base));
  if (!r.ok) throw new Error("elenco dei bandi non disponibile");
  const lettore = r.body.getReader();
  const { value } = await lettore.read();
  lettore.cancel().catch(() => {});
  const testa = new TextDecoder().decode(value || new Uint8Array()).slice(0, 400);
  const n = (testa.match(/"n":(\d+)/) || [])[1] || "?";
  const agg = (testa.match(/"aggiornato":"([^"]*)"/) || [])[1] || "";
  return `Bandi aperti o di prossima apertura: ${n} (dati del ${agg}). Per l'elenco completo usare formato json.`;
}

// Elenco completo (formato json): bandi.rpc.txt è il testo di bandi.json già scritto come stringa JSON, così la
// risposta si compone attorno al file senza leggerlo né trasformarlo (1 MB non sta nei 10 ms di calcolo).
async function elencoBandiFlusso(env, base, id) {
  const r = await env.ASSETS.fetch(new URL("/mcp-dati/bandi.rpc.txt", base));
  if (!r.ok) throw new Error("elenco dei bandi non disponibile");
  const enc = new TextEncoder();
  const testa = enc.encode(`{"jsonrpc":"2.0","id":${JSON.stringify(id)},"result":{"content":[{"type":"text","text":"`);
  const coda = enc.encode(`"}]}}`);
  const { readable, writable } = new TransformStream();
  (async () => {
    const w = writable.getWriter();
    try {
      await w.write(testa);
      const lettore = r.body.getReader();
      for (;;) { const { done, value } = await lettore.read(); if (done) break; await w.write(value); }
      await w.write(coda);
      await w.close();
    } catch (e) { await w.abort(e).catch(() => {}); }
  })();
  return { id, flusso: readable };
}

async function uguali(a, b) {
  const enc = new TextEncoder();
  const [x, y] = await Promise.all([crypto.subtle.digest("SHA-256", enc.encode(a)), crypto.subtle.digest("SHA-256", enc.encode(b))]);
  const u = new Uint8Array(x), v = new Uint8Array(y); let d = 0;
  for (let i = 0; i < u.length; i++) d |= u[i] ^ v[i];
  return d === 0;
}

const INTEST = { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", "x-robots-tag": "noindex" };
const json = (o, status = 200) => new Response(JSON.stringify(o), { status, headers: INTEST });
const errore = (id, code, message) => ({ jsonrpc: "2.0", id: id ?? null, error: { code, message } });

async function rispondi(env, base, m) {
  const { id, method, params = {} } = m || {};
  if (typeof method !== "string") return errore(id, -32600, "Richiesta non valida");
  if (id === undefined || id === null) return null; // notifica: nessuna risposta
  if (method === "initialize") {
    const v = VERSIONI.includes(params.protocolVersion) ? params.protocolVersion : VERSIONI[0];
    return { jsonrpc: "2.0", id, result: { protocolVersion: v, capabilities: { tools: {} }, serverInfo: { name: "banca-dati-fiscale-studio", title: "Banca dati fiscale di studio", version: "1.0.0" }, instructions: ISTRUZIONI } };
  }
  if (method === "ping") return { jsonrpc: "2.0", id, result: {} };
  if (method === "tools/list") return { jsonrpc: "2.0", id, result: { tools: STRUMENTI } };
  if (method === "tools/call") {
    const a = params.arguments || {};
    try {
      if (params.name === "elenco_bandi" && a.formato === "json") return await elencoBandiFlusso(env, base, id);
      let t;
      if (params.name === "cerca_atti") t = await cercaAtti(env, base, a);
      else if (params.name === "leggi_atto") t = await leggiAtto(env, base, a);
      else if (params.name === "cerca_notizie") t = await cercaNotizie(env, base, a);
      else if (params.name === "cerca_codice_tributo") t = await cercaCodiceTributo(env, base, a);
      else if (params.name === "leggi_articolo") t = await leggiArticolo(env, base, a);
      else if (params.name === "elenco_bandi") t = await elencoBandi(env, base, a);
      else return errore(id, -32602, "Strumento sconosciuto: " + params.name);
      return { jsonrpc: "2.0", id, result: { content: [{ type: "text", text: t }] } };
    } catch (e) {
      return { jsonrpc: "2.0", id, result: { isError: true, content: [{ type: "text", text: "Errore della banca dati: " + (e && e.message || e) + ". Riprova tra poco." }] } };
    }
  }
  if (method === "resources/list") return { jsonrpc: "2.0", id, result: { resources: [] } };
  if (method === "prompts/list") return { jsonrpc: "2.0", id, result: { prompts: [] } };
  return errore(id, -32601, "Metodo non supportato: " + method);
}

export async function onRequest({ request, env, params }) {
  const chiave = String(env.MCP_CHIAVE || "").trim();
  if (chiave.length < 24) return new Response("Connettore non configurato: manca la chiave MCP_CHIAVE.", { status: 503, headers: { "content-type": "text/plain; charset=utf-8" } });
  const auth = request.headers.get("authorization") || "";
  const data = (auth.match(/^Bearer\s+(.+)$/i) || [])[1] || request.headers.get("x-api-key") || (params.percorso || [])[0] || "";
  if (!data || !(await uguali(data.trim(), chiave))) {
    await new Promise(r => setTimeout(r, 500));
    return json(errore(null, -32001, "Non autorizzato"), 401);
  }
  if (request.method === "GET" || request.method === "DELETE") return new Response(null, { status: 405, headers: { allow: "POST" } });
  if (request.method !== "POST") return new Response(null, { status: 405, headers: { allow: "POST" } });
  let corpo;
  try { corpo = await request.json(); } catch { return json(errore(null, -32700, "JSON non valido"), 400); }
  if (Array.isArray(corpo)) {
    const r = (await Promise.all(corpo.map(m => rispondi(env, request.url, m)))).filter(Boolean)
      .map(x => x.flusso ? (x.flusso.cancel().catch(() => {}), errore(x.id ?? null, -32600, "elenco_bandi in formato json va chiesto da solo, non in un gruppo di richieste")) : x);
    return r.length ? json(r) : new Response(null, { status: 202 });
  }
  const r = await rispondi(env, request.url, corpo);
  if (r && r.flusso) return new Response(r.flusso, { headers: INTEST });
  return r ? json(r) : new Response(null, { status: 202 });
}
