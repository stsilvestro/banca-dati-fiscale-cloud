# Documenti dello studio — piano di lavoro

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** dal sito (area riservata) l'utente carica un documento con il pulsante «Carica documenti», vede «Documento caricato», e dalla notte dopo il documento è nella banca dati come «Documento dello studio».

**Architecture:** una Pages Function protetta dal login esistente riceve il file e lo parcheggia in Cloudflare KV (binding `DOCUMENTI`). Il primo giro notturno preleva i file dal KV, li copia nella cartella Drive «Banca dati fiscale - Documenti dello studio» (account principale `gdrive:`), svuota il KV solo dopo la copia riuscita, scarica la cartella in `dati/documenti_studio/` e li importa nel database (tipo `documento-studio`). Esportazione e connettore li mostrano nella categoria «Documenti dello studio».

**Tech Stack:** Cloudflare Pages Functions (JS senza dipendenze), Cloudflare KV, API Cloudflare via `urllib`, Python 3 + sqlite3 + pypdf, rclone, GitHub Actions.

**Spec:** `docs/superpowers/specs/2027-01-01-documenti-dello-studio-design.md`

## Global Constraints

- Tutta l'interfaccia e i messaggi in italiano, parole semplici.
- Sul sito solo il pulsante «Carica documenti» e l'esito; nessun elenco dei documenti.
- Esito riuscito, testo esatto: `Documento caricato: <nome>. Entrerà nella banca dati con l'aggiornamento di stanotte.`
- Formati ammessi: `.pdf`, `.docx`, `.txt`; dimensione massima 25 MB (limite di un valore KV).
- Riga fissa nel riquadro: `Solo materiale di studio: non caricare documenti con dati dei clienti.`
- Nelle risposte i documenti sono materiale interno: mai presentati come norma o prassi.
- Il sito non riceve mai accesso a Google Drive.
- Segreti: mai stampati nei log; li inserisce solo l'utente. Repo pubblico: nessun nome o email dell'utente.
- Nessun `rclone sync` / `rclone delete`; solo `rclone copy`.
- Il KV si svuota solo dopo che `rclone copy` verso Drive è riuscito.
- Se il token Cloudflare non può creare il KV: avviso nel log, sito pubblicato lo stesso, la funzione risponde «Caricamento non ancora attivo».
- Commit con `git -c user.name=stsilvestro -c user.email=364106602+stsilvestro@users.noreply.github.com commit ... -- <percorsi>`, messaggio che termina con `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Lavoro su ramo `documenti-studio`; merge su `main` (che pubblica il sito) solo con l'OK dell'utente.

## Review Focus

1. Nome file con accenti, spazi, `/` o `..`: deve diventare un nome sicuro, mai un percorso fuori cartella (Task 1 e 3).
2. Stesso nome caricato due volte: la seconda versione sostituisce la prima su Drive e nel database, senza doppioni (Task 3).
3. Copia su Drive fallita: i file restano nel KV e si riprovano la notte dopo (Task 3).
4. Documento cancellato dalla cartella Drive: la notte dopo sparisce da `documenti` e `frammenti` (Task 3).
5. PDF scansionato: nota `PDF senza testo`, così il passo OCR esistente lo legge (Task 3).

---

### Task 1: funzione di caricamento `/documenti/carica`

**Files:**
- Create: `sito/functions/documenti/carica.js`
- Test: `scripts/test_documenti_carica.mjs` (stesso schema di `scripts/test_mcp_notizie.mjs`: import del sorgente come data URL)

**Interfaces:**
- Produces: `export async function onRequestPost({ request, env })`. Richiesta: corpo = byte del file (non multipart), intestazione `x-nome` = `encodeURIComponent(nome originale)`. Risposta JSON `{ok:true, nome}` (200) oppure `{ok:false, errore}` con 400/413/415/503.
- Chiave KV: `doc:<ISO senza due punti>-<6 caratteri casuali>`; metadata `{nome, dim, quando}` (nome già ripulito).
- Produces (export per i test e per Task 3 come regola condivisa): `export function nomeSicuro(s)` — toglie percorsi (`/`, `\`), caratteri di controllo e `..`, accorcia a 120 caratteri mantenendo l'estensione; stringa vuota se non resta nulla.

- [ ] **Step 1: scrivere i test** — con un finto `env.DOCUMENTI = { put(k, v, {metadata}) {...} }`:
  - `carica un pdf`: 200, `ok:true`, una `put` con metadata.nome `"Circolare 1.pdf"`.
  - `senza binding`: `env` senza `DOCUMENTI` → 503, errore `"Caricamento non ancora attivo"`.
  - `estensione non ammessa`: `x-nome` `"foto.jpg"` → 415.
  - `troppo grande`: `content-length` 26214401 → 413, nessuna `put`.
  - `file vuoto` o `x-nome` mancante → 400.
  - `nomeSicuro("../../a/b\\c.pdf") === "c.pdf"`, `nomeSicuro("Nota ènte.docx") === "Nota ènte.docx"`.
- [ ] **Step 2:** `node --test scripts/test_documenti_carica.mjs` → FAIL (file assente).
- [ ] **Step 3: implementare** `carica.js`. Passare `request.body` (stream) a `env.DOCUMENTI.put` per non consumare CPU (piano gratuito 10 ms); controllare prima `content-length` (assente → 411/400). Rifiutare se l'intestazione `origin` c'è ed è diversa dall'host della richiesta (403). Il login lo fa già `functions/_middleware.js`: non toccarlo.
- [ ] **Step 4:** `node --test scripts/test_documenti_carica.mjs` → PASS.
- [ ] **Step 5: commit** `sito/functions/documenti/carica.js scripts/test_documenti_carica.mjs`.

### Task 2: riquadro «Carica documenti» nella pagina del sito

**Files:**
- Modify: `sito/pagina/banca-dati.html` — nuova `<section class="fxpanel">` nella vista `#v-fonti`, subito dopo il pannello «Riepilogo dell'archivio», più il JS del pulsante.

**Interfaces:**
- Consumes: `POST /documenti/carica` (Task 1).

- [ ] **Step 1:** riquadro con titolo «I tuoi documenti», la riga fissa dei Global Constraints, un `<input type="file" accept=".pdf,.docx,.txt" hidden>` e un pulsante «Carica documenti» che lo apre; zona esito `role="status"`. Stile con le classi già presenti (`fxpanel`, pulsanti dell'area riservata), nessun colore scritto a mano.
- [ ] **Step 2:** alla scelta del file: controllo di estensione e dimensione lato pagina (stessi limiti), pulsante disabilitato con «Caricamento in corso…», `fetch` con corpo = file e `x-nome`; esito riuscito con il testo esatto dei Global Constraints (nome inserito con `textContent`), altrimenti `errore` della risposta; 401 → «Accesso scaduto: rientra nel sito e riprova».
- [ ] **Step 3: prova in locale** con `preview_start` su una copia di prova della pagina (la funzione non c'è in locale: simulare il `fetch` nella console per le tre risposte 200/415/503). Controllare console senza errori, mobile 375 px, `scrollWidth == innerWidth`. Poi `resize_window` desktop e `preview_stop`.
- [ ] **Step 4: commit** `sito/pagina/banca-dati.html` (sul ramo: non pubblica).

### Task 3: script `documenti_studio.py` (KV, Drive, database)

**Files:**
- Create: `scripts/documenti_studio.py`
- Test: `scripts/test_documenti_studio.py` (unittest, database temporaneo con `bdf.SCHEMA`)

**Interfaces:**
- Consumes: `bdf.apri_db`, `bdf.testo_pdf`, `fonti._inserisci(db, tipo, titolo, oggetto, data, url, file, fonte, pezzi, note=..., sostituisci=True)`.
- Produces (sottocomandi):
  - `prepara-kv` — trova o crea il namespace KV con titolo `bdf-documenti-studio` e lo collega al progetto Pages `banca-dati-studio` come `DOCUMENTI` (PATCH `deployment_configs.production.kv_namespaces`, mantenendo le altre impostazioni). Legge `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`. Errore di permessi → stampa `::warning::` con il permesso che manca («Workers KV Storage → Modifica») ed esce 0.
  - `preleva --cartella DIR` — per ogni chiave `doc:` del KV scrive `DIR/<nomeSicuro(metadata.nome)>` e annota le chiavi in `DIR/.prelevati.json`. Due chiavi con lo stesso nome: vince la più recente.
  - `svuota --cartella DIR` — cancella dal KV le chiavi di `.prelevati.json`.
  - `importa --dir DATI --cartella DATI/documenti_studio` — allinea il database alla cartella: nuovi e cambiati (impronta SHA-256 diversa) inseriti con `tipo="documento-studio"`, `url="studio:documenti/<nome>"`, `titolo`=nome senza estensione, `data`=data di modifica del file (AAAA-MM-GG), `file="documenti_studio/<nome>"`, `fonte="Documenti dello studio"`; PDF senza testo → `note="PDF senza testo"`; spariti dalla cartella → righe tolte da `documenti`, `frammenti` e dalla tabella `documenti_studio(nome TEXT PRIMARY KEY, impronta TEXT, doc_id INTEGER)`.
  - Funzioni pure per i test: `testo_docx(dati: bytes) -> list[str]` (paragrafi da `word/document.xml` con `zipfile`), `nome_sicuro(s) -> str` (stesse regole di `nomeSicuro` del Task 1).
  - Le chiamate HTTP passano da una funzione `api(metodo, percorso, corpo=None)` sostituibile nei test.
- [ ] **Step 1: scrivere i test:**
  - `test_importa_nuovo_txt`: un `.txt` → una riga `documento-studio`, testo cercabile in `frammenti`.
  - `test_importa_docx`: docx minimo creato in memoria → paragrafi indicizzati.
  - `test_reimporto_uguale_non_duplica` e `test_nuova_versione_sostituisce` (stesso nome, contenuto diverso → stessa riga, testo nuovo).
  - `test_file_tolto_sparisce`: file rimosso → nessuna riga in `documenti` né in `frammenti`.
  - `test_pdf_senza_testo_nota`: PDF senza testo → `note` contiene `PDF senza testo`.
  - `test_nome_sicuro`: `"../../a/b\\c.pdf" → "c.pdf"`.
  - `test_preleva_e_svuota`: finta `api` con due chiavi → due file scritti, `svuota` chiede DELETE solo di quelle due.
- [ ] **Step 2:** `PYTHONIOENCODING=utf-8 python -m unittest scripts/test_documenti_studio.py` → FAIL.
- [ ] **Step 3: implementare** `scripts/documenti_studio.py` con i sottocomandi sopra.
- [ ] **Step 4:** stesso comando → PASS; poi `python -m unittest scripts/test_resilienza.py` ancora verde.
- [ ] **Step 5: commit** `scripts/documenti_studio.py scripts/test_documenti_studio.py`.

### Task 4: giro notturno e pubblicazione

**Files:**
- Modify: `.github/workflows/aggiorna.yml`, `.github/workflows/pubblica_sito.yml`, `aggiorna_cloud.py`
- Test: `scripts/test_resilienza.py`

**Interfaces:**
- Consumes: sottocomandi del Task 3.

- [ ] **Step 1: test** in `test_resilienza.py` (classe `OrdineDeiPassi`): il primo giro contiene il passo `documenti dello studio` prima di `ocr pdf scansionati`; il secondo giro (`lente=True`) non lo contiene. → FAIL.
- [ ] **Step 2:** in `passi_completi` (solo primo giro) aggiungere `passo("documenti dello studio", ["documenti_studio.py", "importa", "--dir", str(BASE), "--cartella", str(BASE / "documenti_studio")], timeout=15 * 60)` subito prima dell'OCR. → test PASS (27+ prove).
- [ ] **Step 3:** `aggiorna.yml`: variabile `DOCUMENTI: "gdrive:Banca dati fiscale - Documenti dello studio"`; nuovo passo prima di «Aggiornamento», `if: contains(steps.tipo.outputs.args, '--mensile')`, `continue-on-error: true`, env `CLOUDFLARE_API_TOKEN`/`CLOUDFLARE_ACCOUNT_ID`: `preleva --cartella nuovi`; se ci sono file, `rclone copy nuovi "$DOCUMENTI"` e, solo se riuscito, `svuota --cartella nuovi`; poi `mkdir -p "$BANCA_DATI_FISCALE/documenti_studio" && rclone copy "$DOCUMENTI" "$BANCA_DATI_FISCALE/documenti_studio"` (cartella assente su Drive = nessun documento, non errore). Stampare solo numero e nomi dei file, mai token.
- [ ] **Step 4:** in entrambi i passi «Pubblica il sito» (aggiorna.yml e pubblica_sito.yml), prima di `pages deploy`: `python ../scripts/documenti_studio.py prepara-kv || true`.
- [ ] **Step 5:** YAML valido: `python -c "import yaml,sys;[yaml.safe_load(open(f,encoding='utf-8')) for f in sys.argv[1:]]" .github/workflows/aggiorna.yml .github/workflows/pubblica_sito.yml`.
- [ ] **Step 6: commit** dei tre file.

### Task 5: esportazione, connettore e Fonti

**Files:**
- Modify: `scripts/esporta_pagina.py`, `sito/functions/mcp/[[percorso]].js`
- Test: `scripts/test_mcp_notizie.mjs` esistente deve restare verde; nuovo test in `scripts/test_documenti_studio.py` per la voce esportata.

- [ ] **Step 1: test** `test_voce_esportata`: con un database temporaneo contenente un `documento-studio`, la funzione che costruisce la voce (estrarre da `esporta_pagina.py` il ramo `else` in una funzione `voce_prassi(...)` se serve per provarla) restituisce `cat == "Documenti dello studio"`, `tipo == "Documento dello studio"`, `fonte == "studio"`, `url == ""`. → FAIL.
- [ ] **Step 2:** `esporta_pagina.py`: `TIPO_LABEL["documento-studio"] = "Documento dello studio"`; `fonte_id` → `"studio"`; categoria `"Documenti dello studio"`; voce nell'elenco `extra` delle Fonti (id `studio`, nome «Documenti dello studio», descrizione «Documenti caricati dallo studio: materiale interno, non è norma né prassi», copertura «N documenti»). → PASS.
- [ ] **Step 3:** connettore: aggiungere `"Documenti dello studio"` all'`enum` di `categoria`; in `ISTRUZIONI` una frase: «I risultati della categoria "Documenti dello studio" sono materiale interno caricato dallo studio: citali come "Documento dello studio", mai come norma o prassi.» `node --test scripts/test_mcp_notizie.mjs scripts/test_mcp_articolo.mjs scripts/test_mcp_codici.mjs` → PASS.
- [ ] **Step 4: commit** dei due file.

## Verifica finale (dopo l'OK dell'utente al merge)

- Merge del ramo su `main` e push: `pubblica_sito.yml` pubblica il sito e, con `prepara-kv`, crea e collega il KV. Dal log: «KV collegato» oppure l'avviso sul permesso mancante (in quel caso spiegare all'utente come ampliare il token; i segreti li inserisce lui).
- L'utente prova il caricamento dal sito; la mattina dopo: documento nella cartella Drive, nella banca dati (`cerca_atti` con il titolo) e KV vuoto.
