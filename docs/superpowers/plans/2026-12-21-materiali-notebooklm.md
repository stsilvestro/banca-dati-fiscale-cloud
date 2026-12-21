# Materiali NotebookLM su richiesta — piano di implementazione

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** dalla Chat AI (pagina claude.ai) e dagli articoli del sito, l'utente, quando lo chiede, manda un quesito o un articolo a un suo taccuino NotebookLM privato e avvia i materiali scelti.

**Architecture:**
- **Connettore della banca dati.** Si aggiunge `leggi_articolo`, che legge il testo degli articoli dello studio e delle uscite della rivista dagli asset del sito.
- **Logica pura `nb_materiali.js`, provata con node.** Copre i titoli dei taccuini, il testo della fonte, gli argomenti dei nove tool di generazione e i messaggi d'errore. È incollata nella pagina claude.ai, che è un file unico.
- **Pagina claude.ai.** Aggiunge il pulsante sotto la risposta, la finestra di scelta e le chiamate al connettore ExtendLM via `claude.use("mcp")`.
- **Sito.** Ogni articolo ha un pulsante che apre la chat con `#chat?art=<id>`.

**Tech Stack:**
- JS nel browser;
- Cloudflare Pages Functions (ESM);
- test con `node` + `node:assert`;
- capacità `mcp` degli artifact claude.ai;
- connettore «ExtendLM Gemini Notebook».

**Spec:** `docs/superpowers/specs/2026-12-21-materiali-notebooklm-design.md`

## Global Constraints
- Niente automatismi: tutto parte da un clic e da una conferma dell'utente.
- Taccuini privati: «Quesiti – <mese> <anno>» e «Articoli – <mese> <anno>», con il mese in italiano minuscolo.
- Lingua dei materiali: `it`.
- Pagina claude.ai (slug 65ff2540-746a-4702-8b96-2ffc91efc736):
  - si modifica solo con `edit_version`, partendo dalla versione online;
  - la capacità si dichiara (`declare_capabilities`, dichiarazione completa) prima di pubblicare il codice che la usa.
- Server dichiarati nella capacità `mcp`:
  - «Perplexity MCP»: perplexity_ask, perplexity_reason, perplexity_research, perplexity_context;
  - «Banca dati fiscale di studio»: cerca_atti, leggi_atto, cerca_notizie, **leggi_articolo**;
  - «ExtendLM Gemini Notebook»: extension_status, list_notebook_users, list_notebooks, create_notebook, add_text_source, più gli eventuali tool di stato scoperti nel Task 3, e generate_report, generate_slide_deck, generate_mind_map, generate_audio_overview, generate_video_overview, generate_infographic, generate_data_table, generate_flashcards, generate_quiz.
- Valori dai connettori resi con `esc()` o textContent. I link si mostrano solo se iniziano con https://.
- `extension_connection` e `auth_user_id` arrivano solo da `extension_status` e `list_notebook_users`. Con più account si chiede quale usare e la scelta si ricorda in localStorage `bdf_nb_user`.
- Il sito resta senza pulsante nei profili clienti. Gli articoli non sono legati ai clienti.
- Ogni pubblicazione richiede l'OK esplicito dell'utente: merge in main (sito e connettore), `declare_capabilities` ed `edit_version`.
- Commit: `git -c user.name=stsilvestro -c user.email=364106602+stsilvestro@users.noreply.github.com commit`, con trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. I file si aggiungono per percorso; `graphify-out/` non va mai aggiunto.

## Review Focus
1. **Estensione scollegata a metà percorso**, per esempio dopo che il taccuino è stato creato. Il pannello deve dire cosa è stato fatto e cosa no, senza far ripartire tutto da capo quando l'utente riprova. A questo servono le chiavi di idempotenza stabili per la stessa risposta.
2. **Limite NotebookLM raggiunto su alcuni materiali.** Gli altri materiali vanno avviati comunque, e per ognuno lo stato va mostrato separatamente.
3. **Fonte non ancora pronta** quando parte la generazione. Va aspettato il suo stato `ready`, con un tempo massimo e un messaggio chiaro.
4. **Testo oltre 100.000 caratteri.** Va troncato con una nota, mai rifiutato.
5. **`leggi_articolo` con id malformato** (`../`, una data sbagliata, un indice fuori elenco). Il connettore risponde con un messaggio e non legge mai file fuori da `articoli/` e `rivista/`.

---

### Task 1: `leggi_articolo` nel connettore

**Files:**
- Modify: `sito/functions/mcp/[[percorso]].js`
- Create: `scripts/test_mcp_articolo.mjs`

**Interfaces:**
- Produces: il tool MCP `leggi_articolo`, input `{ id: string }`.
  - `id` = `studio:<f>`, con `<f>` che rispetta `^[a-z0-9-]+$`: legge `/articoli/<f>.html`.
  - `id` = `rivista:<AAAA-MM-GG>:<n>`, con `<n>` intero da 1: legge `/rivista/<data>.json`, articolo n.
  - Risposta testo: prima riga `TITOLO: …`, poi `RUBRICA:`/`DATA:` se ci sono, una riga vuota, il testo in chiaro (al massimo `MAX_TESTO`), infine `FONTI:` con `- titolo — url` per la rivista.
  - Errori: testo «Articolo non trovato: <id>» oppure «Identificativo non valido…», senza `isError`.

- [ ] **Step 1: scrivere il test che fallisce.** Il test importa il file come modulo da `data:text/javascript,…` (il file è ESM senza package.json) e chiama `onRequest` con `env = { MCP_CHIAVE: 'x'.repeat(30), ASSETS: { fetch } }`. `fetch` è finto e serve:
  - `/articoli/prova-uno.html`: HTML con `<title>Titolo prova</title>`, `<style>`, `.barra` e `<h1>`, più `<p>Primo paragrafo.</p><p>Secondo.</p>`;
  - `/rivista/2026-12-21.json`: `{data, copertina:{titolo:'C'}, articoli:[{rubrica:'In primo piano', titolo:'A1', testo:'Testo A1', fonti:[{titolo:'Circ. 1/E', url:'https://x'}]}]}`;
  - 404 per tutto il resto.

  Asserzioni, sulle richieste JSON-RPC `tools/call`:
  - `tools/list` contiene `leggi_articolo`;
  - `studio:prova-uno` → il testo contiene `TITOLO: Titolo prova`, `Primo paragrafo.` e `Secondo.`, e non contiene `{`, `<p>` né il testo della barra;
  - `rivista:2026-12-21:1` → contiene `TITOLO: A1`, `RUBRICA: In primo piano`, `Testo A1` e `- Circ. 1/E — https://x`;
  - `rivista:2026-12-21:5` e `studio:manca` → `Articolo non trovato`;
  - `studio:../x`, `rivista:21-12-2026:1` e `boh` → `Identificativo non valido`, con `fetch` mai chiamato.
- [ ] **Step 2:** `node scripts/test_mcp_articolo.mjs`. Atteso: FAIL perché `leggi_articolo` manca in tools/list.
- [ ] **Step 3: implementare.**
  - Aggiungere a `STRUMENTI` la voce `leggi_articolo`, con descrizione in italiano e `inputSchema` `{id}` obbligatorio.
  - Aggiungere il ramo in `tools/call` e la funzione `leggiArticolo(env, base, a)`.
  - Per l'HTML: togliere `<style>`, `<script>` e l'elemento `.barra`; convertire `</p>`, `</h1-3>`, `<br>` e `</li>` in a capo; togliere i tag; decodificare le entità di base (`&amp; &lt; &gt; &quot; &#39; &nbsp;`).
  - Aggiungere `leggi_articolo` alle istruzioni del server (`ISTRUZ…`) in una riga.
- [ ] **Step 4:** stesso comando. Atteso: PASS. Poi `node scripts/test_scadenze.mjs` e gli altri `test_calcoli_*.mjs`, che devono restare verdi.
- [ ] **Step 5:** commit «Connettore: leggi_articolo per articoli dello studio e rivista».

### Task 2: logica pura `nb_materiali.js`

**Files:**
- Create: `sito/pagina/nb_materiali.js`
- Create: `scripts/test_nb_materiali.mjs`

**Interfaces:**
- Produces: l'oggetto globale `NBM`, assegnato a `globalThis.NBM` e caricato in node con `vm.runInThisContext`, come gli altri moduli calcoli. Contiene:
  - `MATERIALI`: array di 9 voci `{k, nome, tool}`, in questo ordine:
    - `report` «Report» `generate_report`;
    - `slide` «Presentazione» `generate_slide_deck`;
    - `mappa` «Mappa mentale» `generate_mind_map`;
    - `audio` «Audio» `generate_audio_overview`;
    - `video` «Video» `generate_video_overview`;
    - `info` «Infografica» `generate_infographic`;
    - `tabella` «Tabella dati» `generate_data_table`;
    - `flash` «Flashcard» `generate_flashcards`;
    - `quiz` «Quiz» `generate_quiz`.
  - `titoloTaccuino(tipo:'quesiti'|'articoli', data:Date) → string`.
  - `testoFonte({titolo, domanda?, risposta?, testo?, fonti?:[{titolo,url}]}) → {testo, troncato:boolean}`, con al massimo 100000 caratteri.
  - `chiave(base:string, k:string) → string`: risultato di 16–128 caratteri stampabili, stabile per gli stessi argomenti.
  - `argomenti(k, {conn, user, notebook, source, base}) → {tool, input}`.
  - `esito(errore) → {stato:'limite'|'scollegata'|'errore', msg:string}`.

- [ ] **Step 1: scrivere il test che fallisce.** Asserzioni:
  - `MATERIALI.length===9` e le `k` sono quelle in ordine;
  - `titoloTaccuino('quesiti', new Date(2026,11,21))==='Quesiti – dicembre 2026'`;
  - `titoloTaccuino('articoli', new Date(2027,0,3))==='Articoli – gennaio 2027'`;
  - `testoFonte({titolo:'T', domanda:'D?', risposta:'R.', fonti:[{titolo:'Circ', url:'https://a'}]}).testo` contiene `DOMANDA: D?`, `RISPOSTA:` e `- Circ — https://a`;
  - con una risposta di 150000 caratteri, il testo è lungo al massimo 100000, `troncato===true` e il testo finisce con la nota «[testo troncato]»;
  - `chiave('abc','report')===chiave('abc','report')`, `!==chiave('abc','slide')` e rispetta `/^[!-~]{16,128}$/`;
  - per ogni `k`, `argomenti(k, {conn:'c'.repeat(20), user:'1', notebook:'n', source:'s', base:'b'})` ha `input.language==='it'`, `input.source_ids` uguale a `['s']`, `input.notebook_id==='n'` e `input.auth_user_id==='1'`, e il `tool` è quello di MATERIALI;
  - opzioni fisse:
    - report: `format:'notebooks_artifact_type_briefing_doc'` e `prompt` non vuoto;
    - slide: `format:'detailed_deck'`, `length:'default'`;
    - audio: `format:'deep_dive'`, `length:'default'`;
    - video: `format:'explainer'`, `visual_style:'auto_select'`;
    - info: `orientation:'portrait'`, `visual_style:'professional'`, `detail_level:'standard'`;
    - flash e quiz: `count:'standard'`, `difficulty:'medium'`;
  - `esito({message:'extension_disconnected'}).stato==='scollegata'`;
  - un errore con `quota`, `limit` o `rate` nel testo o nel codice dà `'limite'`; qualsiasi altro dà `'errore'`, sempre con `msg` in italiano.
- [ ] **Step 2:** `node scripts/test_nb_materiali.mjs`. Atteso: FAIL (file mancante).
- [ ] **Step 3: implementare** `sito/pagina/nb_materiali.js`. I prompt sono in italiano e chiedono di restare sulle fonti del taccuino, citare norme e prassi presenti e non inventare. Se il Task 3 mostra codici d'errore diversi, aggiornare `esito` e il test.
- [ ] **Step 4:** stesso comando. Atteso: PASS.
- [ ] **Step 5:** commit «Materiali NotebookLM: logica pura e test».

### Task 3: osservare le risposte reali di ExtendLM (prerequisito del Task 4)

Le risposte dei tool non sono documentate, e la pagina non deve indovinarle.
- [ ] **Step 1:** chiedere all'utente di riaprire il browser con l'estensione ExtendLM, poi `extension_status` e `list_notebook_users`.
- [ ] **Step 2:** con l'account scelto:
  - `create_notebook` «Prova materiali – da eliminare»;
  - `add_text_source` con un testo breve;
  - annotare la forma esatta delle risposte: dove sono notebook_id e source_id, se la creazione è un task da seguire (e con quale tool), e come si capisce che la fonte è `ready`.
- [ ] **Step 3:** avviare solo `generate_report` sulla fonte e annotare la risposta: stato, id ed eventuale errore di limite. Leggere `get_gemini_notebook_usage`.
- [ ] **Step 4:** scrivere le forme osservate nella sezione «Forme osservate» di questo piano, sotto. Aggiornare il manifest (tool di stato e lettura della fonte) e `esito` se serve, con test. Commit.
- [ ] **Step 5:** chiedere all'utente se eliminare il taccuino di prova. Lo elimina lui, oppure io dopo il suo sì.

**Forme osservate (21/12/2026, account indice 1):**
- `extension_status` → `{connected:true, state:"connected", extension_connection:"mcp_connection_…", enabled_capabilities:[…]}`.
- `list_notebook_users` → `{connections:[{extension_connection, emails_shared:false, users:[{auth_user_id:"0"|"1"|"2", is_selected}]}]}`. Nessuna email: la scelta dell'account va chiesta all'utente per indice.
- `create_notebook` → `{item:{notebook_id, title}}` (task durevole, termina in pochi secondi).
- `add_text_source` → `{notebook_id, source_id, source_status:"unknown", status:"added", title}`. `source_status` è «unknown» ma la generazione con quel `source_id` parte lo stesso: non attendere «ready».
- `generate_report` → `{artifact_id, status:"generating"}`: ritorna subito, il report si completa dopo.
- `get_gemini_notebook_usage` → `{status:"metered", generate_later_available, actions:[{action, estimated_cost_percent, has_sufficient_quota, generate_later_slots_left}], windows:[{kind:"five_hour"|"weekly", remaining_percent, resets_at_unix_ms}]}`. Costo stimato per run: slide 46,6%, video 41,4%, audio 38,9%, infografica 8,1%, report 5,6%, tabella 5,0%, quiz 2,7%, flashcard 2,2%, mappa 0,5% (finestra 5 ore). Tutti e nove insieme superano il 100%: la pagina deve avvisare e gestire «limite».
- Tool di stato da dichiarare nel manifest: `extension_status`, `list_notebook_users`, `create_notebook`, `add_text_source`, `get_gemini_notebook_usage`, più i nove `generate_*`.

### Task 4: pagina claude.ai — pulsante, finestra e chiamate

**Files:**
- Modify: pagina online (slug sopra), con le modifiche in `$TEMP/nb_modifiche.json` applicate con `applica_modifiche.py` alla copia di prova `prova-pagina/index.html`, partendo dalla versione online riallineata in `banca-dati-pagina/index.html`.

**Interfaces:**
- Consumes:
  - `NBM` (Task 2), incollato tra i commenti `/* NBM inizio */` e `/* NBM fine */`, identico a `sito/pagina/nb_materiali.js`;
  - `leggi_articolo` (Task 1);
  - le forme del Task 3.
- Produces:
  - pulsante `data-chnb` «Materiali NotebookLM» in `.chact`, dentro `chBollaHtml`;
  - finestra `#nbDlg` con nove caselle `name=nbm` tutte spuntate, la nota privacy, la scelta account (se più di uno) e i pulsanti Avvia e Annulla;
  - funzione `nbAvvia({tipo, titolo, domanda, risposta, testo, fonti, base})`;
  - `chDaURL` gestisce anche `art=`.

- [ ] **Step 1:**
  - riallineare la copia locale alla versione online: `read_artifact` a parti e confronto delle righe con `total_lines`;
  - annotare la versione V.
- [ ] **Step 2: test in browser con stub.** Avviare `prova-pagina` con `window.claude` simulato e uno stub di `mcp.callTool` che registra le chiamate e risponde con le forme del Task 3. Scenari da verificare:
  - **Risposta presente, avvio completo.** Clic su «Materiali NotebookLM», Avvia con tutto spuntato. Attesi: `extension_status`, `list_notebook_users`, `list_notebooks` (taccuino assente), `create_notebook` col titolo del mese, `add_text_source`, attesa `ready`, nove `generate_*`. Il pannello mostra il link al taccuino e nove righe «avviato».
  - **Limite su `generate_video_overview`.** Riga «non avviato: limite raggiunto», le altre «avviato».
  - **`extension_status` scollegata.** Messaggio «Apri il browser con l'estensione ExtendLM…» e nessun'altra chiamata.
  - **Taccuino del mese già presente.** Nessuna `create_notebook`.
  - **`#chat?art=studio:x`.** `leggi_articolo` chiamato, scheda dell'articolo con il pulsante, poi il taccuino «Articoli – …».

  In questo step questi scenari falliscono: il codice non c'è.
- [ ] **Step 3: implementare** in `nb_modifiche.json`:
  - CSS breve dopo `.view.on{display:block}`;
  - blocco NBM;
  - pulsante nel template;
  - gestione del clic nel listener di `#chLog`, ricavando la domanda con `chDomandaDi` e il testo con `stTestoPiano`;
  - finestra e orchestrazione con `CH.mcp.callTool('ExtendLM Gemini Notebook', …, {cache:false})`, chiamando le generazioni una alla volta e mostrando lo stato a ogni passo;
  - estensione di `chDaURL` per `art`.

  Applicare con `applica_modifiche.py`, che controlla anche la sintassi.
- [ ] **Step 4:** rifare gli scenari dello Step 2: tutti passano. Controllare anche:
  - nessun errore in console;
  - vista mobile senza scorrimento orizzontale;
  - Indice e Chat che si aprono.
- [ ] **Step 5:** commit del JSON delle modifiche in `docs/superpowers/plans/nb_modifiche.json`, così resta traccia.

### Task 5: pulsanti sul sito

**Files:**
- Modify: `sito/pagina/banca-dati.html`

**Interfaces:**
- Consumes: il formato `art=` del Task 4.
- Produces:
  - pulsante `data-nbart="studio:<f>"` «Materiali NotebookLM» in `exStudio`, accanto a «Leggi l'articolo» e «Scarica il PDF»;
  - pulsante `data-nbart="rivista:<data>:<n>"` per ogni articolo di un'uscita della rivista;
  - in `route()`, nel caso SITO + chat, passaggio di `art` oltre a `q`.

- [ ] **Step 1: test Playwright locale, server 8770 da `sito/pagina`.** Con `window.open` simulato, il clic sul pulsante di un articolo dello studio deve aprire `https://claude.ai/artifact/DbWXG7Xd5KBYe5gK3jKB5w#chat?art=studio%3A<f>`. Lo stesso per un articolo della rivista, con una uscita di prova temporanea in `sito/pagina/rivista/`. Prima dell'implementazione il pulsante non c'è e il test fallisce.
- [ ] **Step 2:** implementare il pulsante (`f` passato con `encodeURIComponent`) e il gestore del clic, poi rifare il test: deve passare.
- [ ] **Step 3:** togliere i file temporanei (`rivista/` di prova, `.playwright-mcp`) e fare il commit.

### Task 6: pubblicazione (ogni passo con l'OK dell'utente)
- [ ] **Step 1: OK dell'utente, poi merge `--no-ff` del ramo in main e push.** Con il push `pubblica_sito.yml` pubblica sito e connettore. Controllare che il run riesca.
- [ ] **Step 2:** chiedere all'utente di aggiornare il connettore «Banca dati fiscale di studio» su claude.ai, così compare `leggi_articolo`, se non compare da solo. Verificarlo con una chiamata reale a `leggi_articolo` da questa sessione.
- [ ] **Step 3: OK dell'utente, poi `declare_capabilities` con la dichiarazione completa.** Mantenere `db`, `downloads`, `sample` e `user` invariati e usare l'`mcp` delle Global Constraints. Poi `edit_version` con `nb_modifiche.json` sulla versione online, ricontrollata subito prima.
- [ ] **Step 4:**
  - riallineare la copia locale;
  - aggiornare la memoria: `index-online-diverso-dal-locale.md` e una nuova memoria per i materiali NotebookLM;
  - chiedere all'utente una prova sulla pagina vera, con un quesito e un articolo.
