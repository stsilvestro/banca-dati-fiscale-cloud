# Calcoli dello studio — base comune e lotto 1 (Locazioni) — piano di lavoro

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** nella finestra Strumenti del sito, una voce «Calcoli dello studio» con due strumenti (adeguamento ISTAT del canone, imposta di registro sulle locazioni) che calcolano nel browser e producono un prospetto da salvare in PDF con la stampa del browser.

**Architecture:** calcoli in file JS a funzioni pure (`calcoli_locazioni.js`, `calcoli_prospetto.js`) provati con `node --test`; interfaccia e stampa dentro `banca-dati.html`, sul modello di Scadenze (`body.sdp`). Gli indici ISTAT arrivano da uno script Python eseguito ogni notte in cloud da `aggiorna.yml`, che scrive `archivio/tabelle_calcoli.json`, come lo scadenzario.

**Tech Stack:** JavaScript nel browser (nessuna libreria), Node `node:test`, Python 3.12 (`unittest`), GitHub Actions, API SDMX dell'ISTAT.

**Spec:** `docs/superpowers/specs/2026-12-20-calcoli-studio-design.md`

## Global Constraints

- Tutto nel browser: i dati del cliente non escono dal PC; il campo «Cliente / riferimento» non si salva da nessuna parte.
- Intestazione dello studio: una sola casella di testo (2-4 righe), salvata solo in `localStorage` con chiave `cdStudio`. Mai nome o dati dello studio nel repository.
- Stile site123 come il resto del sito (riusare classi e struttura di `vistaCalcoli`: `stcard`, `cvnav`, `note`, etichette con campi). Testi in italiano semplice.
- Nota finale di ogni prospetto, testo esatto: «Calcolo indicativo, da verificare dal professionista sul caso concreto.»
- Mai inventare dati: ogni numero viene da una fonte letta (vedi «Fonti verificate» sotto). Se manca un dato, lo strumento non calcola e dice quale dato manca.
- Download solo in cloud. Sul PC lo script ISTAT si prova solo con file campione in `scripts/test_dati/istat/`.
- Le modifiche alla pagina seguono la skill `pagina-banca-dati`; pubblicazione (push su main) solo dopo l'OK dell'utente.
- Commit: `git -c user.name=stsilvestro -c user.email=364106602+stsilvestro@users.noreply.github.com commit`, file aggiunti per percorso, trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; mai `graphify-out/`; togliere i dati di prova da `sito/pagina` prima di ogni commit.

## Fonti verificate (da citare nei prospetti, con link al testo vigente)

- **Registro, dal 1/1/2027: D.Lgs. 1 agosto 2025, n. 123 (testo unico)**, art. 205 (decorrenza 1/1/2027); art. 204 c.1 lett. f) abroga il DPR 131/1986 e la sua tariffa da quella data.
  - Tariffa Parte I, art. 5: fondi rustici 0,50%; immobili strumentali (art. 37 c.1 lett. h, D.Lgs. 10/2026), anche se soggetti a IVA, 1%; ogni altro caso 2%.
  - Nota I: pagamento per l'intera durata → imposta ridotta di una percentuale pari alla metà del tasso legale × numero delle annualità.
  - Nota II: minimo 67,00 € per locazioni e affitti. Nota III: fondi rustici, minimo 67 €.
  - Art. 21 c.1 e c.3: pagamento entro 30 giorni; annuale o per l'intera durata; annualità successive e proroghe entro 30 giorni.
  - Art. 39 c.2: gli aggiornamenti ISTAT non toccano l'annualità in cui avvengono.
  - Art. 45 c.1: arrotondamento all'euro (sotto 50 centesimi per difetto, altrimenti per eccesso).
  - Link: `https://www.normattiva.it/uri-res/N2Ls?urn:nir:stato:decreto.legislativo:2025-08-01;123`.
- **Tasso legale 2027 = 3,40%**: D.M. 14 dicembre 2026, G.U. n. 291 del 15/12/2026 (2026 = 1,60%).
- **Codici tributo F24 Elide** (Risoluzione 14/E del 24/01/2014, banca dati `d3174`):
  - 1500 prima registrazione;
  - 1501 annualità successive;
  - 1504 proroghe.
  - La risoluzione richiama il DPR 131/1986: il prospetto aggiunge «verificare se l'Agenzia ha istituito nuovi codici per il testo unico in vigore dal 2027».
- **Cedolare secca**: D.Lgs. 23/2011, art. 3 c.2 (sostituisce registro e bollo, anche su risoluzioni e proroghe) e c.11 (aggiornamento del canone sospeso per la durata dell'opzione). Prima di pubblicare, ricontrollare la vigenza sulla banca dati (`d16577`).
- **L. 392/1978, art. 32** (banca dati `d96217`): aggiornamento annuale concordato tra le parti, non oltre il 75% della variazione ISTAT, per i contratti di durata non superiore a quella dell'art. 27.
- **ISTAT FOI**: API SDMX `https://esploradati.istat.it/SDMXWS/rest/`. La vecchia base 2015 è `DCSP_FOI1B2015`; la nuova base 2025, dal 2026, è `169_748_DF_DCSP_FOI1B2025_1`. La serie «senza tabacchi» e la variazione tendenziale si individuano nel Task 1.
- **Tecnica di lettura Normattiva** (gli URL `~artN` e il web-fetch non funzionano):
  1. aprire nel browser della app la pagina dell'atto;
  2. `fetch` in JS degli URL `showArticle('/atto/caricaArticolo?...')`;
  3. `flagTipoArticolo=1&` = articoli del testo unico; Allegato 1 = Tariffa.

## Decisioni prese in questo piano

- **Adeguamento ISTAT:**
  - si usa la **variazione tendenziale pubblicata dall'ISTAT** (mese su stesso mese dell'anno prima) per il mese di riferimento scelto dall'utente; il mese predefinito è quello prima del mese di aggiornamento;
  - si usa la variazione pubblicata dall'ISTAT, così non si calcola un raccordo tra basi. Se l'ISTAT non pubblica la tendenziale per la serie, il Task 1 si ferma e si chiede all'utente;
  - nuovo canone = canone × (1 + variazione × percentuale contrattuale / 10000), arrotondato al centesimo; canone mensile = annuo / 12, al centesimo.
- **Registro:**
  - aliquota × canone annuo (o somma dei canoni per l'intera durata), riduzione della Nota I, arrotondamento all'euro, minimo 67 € dove la Nota II lo prevede;
  - il tasso legale è quello dell'anno del versamento, preso da `TASSI_STORICI` della pagina;
  - i versamenti con scadenza prima del 1/1/2027 non si calcolano: compaiono con la dicitura «regole precedenti (DPR 131/1986), non calcolato»;
  - le scadenze che cadono di sabato, domenica o festivo passano al primo giorno lavorativo con `SDZ.lavorativo` di `scadenze.js`.
- **Tabella ISTAT vecchia:** se l'ultimo mese disponibile è più vecchio di 2 mesi rispetto a oggi, compare un avviso. Se manca il mese richiesto, lo strumento non calcola.
- **Stampa:** contenitore `#cdStampa` figlio diretto di `body`. La stampa con `body.cdp` nasconde ogni altro figlio di `body`, compresa la finestra `#chDlg`.

## Review Focus

1. **Variazione ISTAT negativa:** si calcola il canone ridotto e compare l'avviso «variazione negativa: controllare se il contratto prevede anche le riduzioni». Test nel Task 3.
2. **Uso commerciale con 100%:** si calcola con la percentuale scelta e compare l'avviso sul limite del 75% (L. 392/1978 art. 32). Test nel Task 3.
3. **Canone «a scaletta» con un numero di canoni diverso dalla durata:** errore «servono N canoni annui, uno per annualità»; nessun calcolo. Test nel Task 3.
4. **Contratto registrato nel 2026 con annualità successive dal 2027:** il 2026 è «non calcolato», il 2027 e i seguenti sono calcolati. Test nel Task 3.
5. **Abitativo affittato da un locatore con partita IVA:** non si applica in silenzio il 2%. Lo strumento segue l'art. 44 c.1 del testo unico, letto nel Task 3 Step 1. Test nel Task 3.
6. **Campi con testo HTML** (`<b>`, `&`) nel cliente o nell'intestazione: nel prospetto compaiono come testo, non come codice. Test nel Task 2.

---

### Task 1: Trovare in cloud la serie ISTAT giusta e un campione

**Files:**
- Create: `scripts/prova_istat.py`, `.github/workflows/prova-istat.yml`
- Create (dal risultato): `scripts/test_dati/istat/foi_b2015.csv`, `scripts/test_dati/istat/foi_b2025.csv` (campioni ridotti a ~30 righe)

**Interfaces:**
- Produces: le chiavi SDMX (dataflow + chiave della serie FOI senza tabacchi, misura «variazione tendenziale») e il formato di risposta, scritti in testa a `scripts/tabelle_calcoli.py` nel Task 4.

- [ ] **Step 1:** scrivere `prova_istat.py`, che salva in `risultati_istat.json`:
  - (a) i dataflow il cui nome contiene «FOI» (`GET dataflow/IT1`);
  - (b) per i due dataflow citati sopra, le dimensioni e le codelist (`datastructure` con `references=children`);
  - (c) le prime 40 righe di una risposta dati in SDMX-CSV (header `Accept: application/vnd.sdmx.data+csv;version=1.0.0`), periodo dal 2025-01, per la serie senza tabacchi, sia come indice sia come variazione tendenziale.
  - Timeout 60 s per richiesta; nessun errore deve fermare le altre richieste.
- [ ] **Step 2:** creare `prova-istat.yml` (`workflow_dispatch`, ubuntu, Python 3.12), con lo stesso schema di `prova-fonti.yml`; artifact `risultati-prova-istat`.
- [ ] **Step 3:** commit, push, avvio con `gh workflow run prova-istat.yml`, poi lettura con `gh run download`.
  - Expected: nel JSON c'è una serie «senza tabacchi» con la variazione tendenziale mensile, per la base 2015 (fino a dicembre 2025) e per la base 2025 (dal 2026).
  - Se manca la tendenziale nella base 2025: fermarsi e chiedere all'utente; non calcolare un raccordo in proprio.
- [ ] **Step 4:** salvare i due campioni ridotti in `scripts/test_dati/istat/`; commit.

### Task 2: Prospetto comune (modello di stampa)

**Files:**
- Create: `sito/pagina/calcoli_prospetto.js`, `scripts/test_calcoli_prospetto.mjs`

**Interfaces:**
- Produces: `CDP.prospettoHTML(p) -> string`, dove `p = {studio: string, cliente: string, titolo: string, data: 'AAAA-MM-GG', esito: {risultato: string, cosaFare: string[], spiegazione: string}, tecnico: {dati: [etichetta, valore][], tabelle: {nome, fonte, aggiornato}[], passaggi: string[], norme: {testo, url}[]}, avvisi: string[]}`. Esportato come `const CDP` + `module.exports` (stesso schema di `scadenze.js`).

- [ ] **Step 1: test**
  - `prospetto completo`: l'HTML contiene, in quest'ordine, intestazione, titolo, «Riferimento: …», data in forma `20/12/2026`, la sezione cliente (`<section class="cdp-cliente">`), la sezione tecnica (`<section class="cdp-tecnico">`) e la nota finale esatta.
  - `senza intestazione`: con `studio: ''` non c'è il blocco intestazione; il titolo c'è.
  - `testo come testo`: con `cliente: 'Rossi & <b>Figli</b>'` compare `Rossi &amp; &lt;b&gt;Figli&lt;/b&gt;`; anche `studio` e i testi a più righe vanno a capo con `<br>`.
  - `link norme`: ogni norma diventa `<a href="url">testo</a>`; gli URL che non iniziano con `https://` vengono scartati.
- [ ] **Step 2:** `node --test scripts/test_calcoli_prospetto.mjs` → FAIL (modulo mancante).
- [ ] **Step 3:** implementare `prospettoHTML`. La sezione cliente va in pagina 1 (`break-after: page` sulla sezione cliente nel CSS del Task 5).
- [ ] **Step 4:** stesso comando → PASS. Commit.

### Task 3: Calcoli delle locazioni

**Files:**
- Create: `sito/pagina/calcoli_locazioni.js`, `scripts/test_calcoli_locazioni.mjs`

**Interfaces:**
- Consumes: nessuno (`lavorativo` passato come parametro; nei test `require('../sito/pagina/scadenze.js').lavorativo`).
- Produces (oggetto `CLOC`, esportato con `module.exports = CLOC`):
  - `CLOC.adeguamentoIstat({canone, meseRif: 'AAAA-MM', percentuale: 75|100, uso: 'abitativo'|'commerciale', cedolare: bool}, foi) -> {ok: bool, errore?, nuovoAnnuo, nuovoMensile, variazione, applicata, avvisi: string[]}`, dove `foi = {var12: {'AAAA-MM': number}, ultimo: 'AAAA-MM'}`;
  - `CLOC.registroLocazione({tipo: 'abitativo'|'strumentale'|'rustico', canoni: number[], durata: int anni, inizio: 'AAAA-MM-GG', modo: 'annuale'|'intera', cedolare: bool, prorogaAnni?: int}, {tassoLegale: anno -> number|undefined, lavorativo: Date -> Date}) -> {ok, errore?, versamenti: {annualita, scadenza: 'AAAA-MM-GG', base, aliquota, riduzione, imposta, codice: '1500'|'1501'|'1504', calcolato: bool, nota?}[], avvisi}`;
  - `canoni` ha 1 elemento (canone fisso) oppure `durata` elementi (scaletta).

- [ ] **Step 1: rileggere su Normattiva** (tecnica sopra) la Nota II della Tariffa art. 5 e l'art. 21 c.1 del testo unico. Annotare nel ledger, citando il testo:
  - se il minimo di 67 € vale per ogni versamento annuale o solo per la prima registrazione e per l'intera durata;
  - da quale data decorrono i 30 giorni della prima registrazione (stipula o decorrenza);
  - **norma transitoria**: rileggere l'art. 205 e gli articoli vicini. Il testo unico vale per i *versamenti* dal 1/1/2027, oppure solo per i contratti *stipulati o registrati* da quella data? Se vale solo per i contratti nuovi, un contratto del 2026 resta al DPR 131/1986 anche per le annualità e le proroghe dal 2027: lo strumento non le calcola e lo dice;
  - **tasso legale della Nota I**: di quale anno (registrazione o versamento), secondo il testo della Nota;
  - **locatore soggetto IVA con immobile abitativo**: rileggere l'art. 44 c.1. Se in quel caso il registro è in misura fissa (o comunque diverso dal 2%), aggiungere l'input `locatoreIva: bool`: per l'abitativo lo strumento risponde «non calcolato» e cita la norma.
  - Se il testo non lo dice, chiedere all'utente e non scegliere da soli.
  - Adattare di conseguenza le attese dei test «minimo», «scadenze», «registrato nel 2026», «tasso legale» e «locatore IVA».
- [ ] **Step 2: test adeguamento** (canone 12.000):
  - var 1,2, 75% → `nuovoAnnuo 12108`, `nuovoMensile 1009`, `applicata 0.9`;
  - 100% → `12144`;
  - var −0,4, 75% → `11964` con l'avviso sulla variazione negativa;
  - commerciale al 100% → calcola e avvisa sul limite del 75% (art. 32 L. 392/1978);
  - cedolare → `ok:false`, il messaggio cita l'art. 3 c.11 del D.Lgs. 23/2011;
  - mese assente da `var12` → `ok:false`, «dato ISTAT di <mese> non disponibile»;
  - `ultimo` più vecchio di 2 mesi rispetto al mese corrente → avviso «tabella ISTAT non aggiornata».
- [ ] **Step 3: test registro** (tasso legale 2027 = 3,4; inizio 2027-02-01):
  - abitativo, 12.000, annuale, 4 anni → primo versamento 240 (1500), poi 3 da 240 (1501), alle date dell'anno dopo;
  - abitativo, 3.000 → 67 (minimo);
  - intera durata, 12.000 × 4 → base 48.000, imposta 960, riduzione 6,8% = 65,28 → **895**;
  - scaletta [10.000, 11.000, 12.000, 12.000], intera durata → 900 − 61,20 → **839**;
  - strumentale 30.000 annuale → 300; rustico 5.000 → 67;
  - cedolare → `ok:false` (art. 3 c.2);
  - scaletta con 3 canoni e durata 4 → errore;
  - inizio 2026-03-01, annuale, 4 anni → il versamento del 2026 ha `calcolato:false` e la nota «regole precedenti (DPR 131/1986), non calcolato»; i seguenti sono calcolati (oppure tutti non calcolati, se lo Step 1 trova che il testo unico vale solo per i contratti nuovi);
  - proroga di 2 anni, 12.000, annuale → due versamenti da 240, codice 1504; intera durata → 480 − 3,4% (1,7 × 2) = 463,68 → **464**;
  - abitativo con locatore soggetto IVA → secondo lo Step 1 (se misura fissa: `ok:false` con la norma citata);
  - scadenza che cade di domenica → spostata al lunedì;
  - `tassoLegale(anno)` undefined con intera durata → `ok:false`, «tasso legale <anno> non disponibile».
- [ ] **Step 4:** `node --test scripts/test_calcoli_locazioni.mjs` → FAIL.
- [ ] **Step 5:** implementare. Arrotondamento all'euro per ogni versamento: `Math.round` su importo in centesimi interi (art. 45 c.1). Riduzione in percentuale = `tasso / 2 × annualità`.
- [ ] **Step 6:** stesso comando → PASS. Poi `node --test scripts/test_scadenze.mjs scripts/test_calcoli_prospetto.mjs scripts/test_calcoli_locazioni.mjs` → PASS. Commit.

### Task 4: Tabelle ISTAT ogni notte in cloud

**Files:**
- Create: `scripts/tabelle_calcoli.py`, `scripts/test_tabelle_calcoli.py`
- Modify: `.github/workflows/aggiorna.yml` (passo «Dati del sito», dopo lo scadenzario)

**Interfaces:**
- Consumes: chiavi e formato trovati nel Task 1.
- Produces: `archivio/tabelle_calcoli.json` =
  ```json
  {"aggiornato": "AAAA-MM-GG", "foi": {"fonte": "ISTAT · Indice FOI senza tabacchi", "url": "<pagina ISTAT>", "aggiornato": "AAAA-MM-GG", "ultimo": "AAAA-MM", "var12": {"AAAA-MM": 1.2}}}
  ```
  `var12` è la variazione tendenziale pubblicata (una cifra decimale). Base 2015 fino a 2025-12, base 2025 dal 2026-01; in caso di sovrapposizione vince la base 2025.

- [ ] **Step 1: test** (`unittest`, con i campioni del Task 1):
  - `test_leggi_csv`: legge `foi_b2025.csv` e ottiene i mesi attesi con i valori del campione;
  - `test_unione_basi`: unisce le due basi con la regola sopra;
  - `test_precedente_se_errore`: con `scarica` che solleva un errore, `main` riscrive il file precedente senza modificarlo ed esce con 0;
  - `test_nessun_file_se_vuoto`: senza dati e senza file precedente, non scrive nulla ed esce con 0, stampando `::warning::`.
- [ ] **Step 2:** `python -X utf8 -m unittest scripts.test_tabelle_calcoli -v` → FAIL.
- [ ] **Step 3:** implementare `main(argv=None, scarica=scarica_web, oggi=None) -> int`, con argomenti `cartella_uscita --precedente PERCORSO`, sullo schema di `scadenzario.py` (UA, timeout, `scarica` iniettabile).
- [ ] **Step 4:** stesso comando → PASS; `python -X utf8 -m unittest scripts.test_scadenzario -v` ancora PASS.
- [ ] **Step 5:** in `aggiorna.yml`, dopo lo scadenzario:
  ```bash
  rclone copy "$MOTORE" precedente --include "pagina_tabelle_calcoli.json" || true
  timeout 5m python scripts/tabelle_calcoli.py pubblica/archivio --precedente precedente/pagina_tabelle_calcoli.json || echo "::warning::tabelle dei calcoli non aggiornate"
  ```
  Insieme alle altre copie in `pagina_drive`:
  ```bash
  [ -s pubblica/archivio/tabelle_calcoli.json ] && cp pubblica/archivio/tabelle_calcoli.json pagina_drive/pagina_tabelle_calcoli.json || true
  ```
- [ ] **Step 6:** commit; verifica in cloud nel Task 6.

### Task 5: Interfaccia «Calcoli dello studio» e stampa

**Files:**
- Modify: `sito/pagina/banca-dati.html`

**Interfaces:**
- Consumes: `CDP.prospettoHTML`, `CLOC.adeguamentoIstat`, `CLOC.registroLocazione`, `SDZ.lavorativo`, `TASSI_STORICI`, `getJSON('archivio/tabelle_calcoli.json')`.

- [ ] **Step 1:** includere `<script src="calcoli_prospetto.js"></script><script src="calcoli_locazioni.js"></script>` accanto a `scadenze.js` (riga ~1185).
- [ ] **Step 2:** tasso legale 2027:
  - in `TASSI_LEGALI` (riga ~3051) aggiungere `[2027,3.4]`, con un commento che cita il D.M. 14/12/2026, G.U. 291 del 15/12/2026;
  - alla riga ~3057 sostituire `[2027,null]` con `[TASSI_LEGALI.at(-1)[0]+1,null]`.
- [ ] **Step 3 (cambiato su richiesta dell'utente del 20/12):** togliere da Strumenti i pulsanti «Fogli di calcolo» e «Calcoli e verifiche» con il loro codice e ogni rimando nella pagina. Una voce Strumenti **per ogni strumento**, senza raggruppare: `data-tool="istat"` «Adeguamento ISTAT del canone» e `data-tool="registro"` «Imposta di registro sulle locazioni», in `stVistaNuova` → `vistaIstat`, `vistaRegistro`. Intestazione dello studio e «Cliente / riferimento» in testa a ogni strumento (stessa chiave `cdStudio`). `TASSI_LEGALI`/`TASSI_STORICI` restano (servono al registro).
- (testo originale, superato) nuovo pulsante in Strumenti dopo «Calcoli e verifiche»: `data-tool="calcolistudio"`, testo «Calcoli dello studio».
  - Aggiungere `calcolistudio:vistaCalcoliStudio` in `stVistaNuova`.
  - `vistaCalcoliStudio(b,t)` con lo stesso schema di `vistaCalcoli`:
    1. nota in alto («i dati non escono dal PC; il riferimento del cliente non viene salvato»);
    2. casella «Intestazione dello studio» (textarea, salvata in `localStorage.cdStudio` quando cambia);
    3. campo «Cliente / riferimento» (solo in memoria);
    4. due schede, «Adeguamento ISTAT del canone» e «Imposta di registro sulle locazioni».
  - Ogni scheda ha il modulo con i dati del Task 3, il risultato a schermo che si aggiorna subito, gli avvisi e il pulsante «Prospetto PDF».
  - Sotto la scheda ISTAT: «Indici ISTAT aggiornati al <data> (ultimo mese <mese>)», oppure l'avviso se il file manca.
  - Per l'intera durata c'è un campo canoni separati da `;` per la scaletta.
- [ ] **Step 4:** stampa. In fondo a `body`, `<div id="cdStampa" hidden></div>` e il CSS:
  ```css
  @media print{
    body.cdp>:not(#cdStampa){display:none!important}
    body.cdp #cdStampa{display:block!important}
    .cdp-cliente{break-after:page}
  }
  ```
  - Il pulsante riempie `#cdStampa` con `CDP.prospettoHTML(...)`, aggiunge la classe `cdp` a `body` e chiama `print()`.
  - `afterprint` toglie la classe e svuota `#cdStampa`.
  - Il prospetto ha caratteri e colori site123 e il testo nero su bianco.
- [ ] **Step 5: verifica nel browser** (skill `pagina-banca-dati` per avvio e prova in locale):
  - console senza errori;
  - i casi di prova danno gli stessi numeri del Task 3;
  - con `emulate_media print` di Playwright il prospetto ha la pagina cliente, poi il dettaglio, la nota finale e niente altro della pagina;
  - dopo l'uso, `localStorage` contiene `cdStudio` e nessun dato del cliente;
  - nessun rimando rimasto a «Fogli di calcolo» o «Calcoli e verifiche».
  - Togliere i file di prova da `sito/pagina`; commit.

### Task 6: Prova in cloud e pubblicazione

- [ ] **Step 1:** chiedere all'utente l'OK per pubblicare (push su main). Dopo l'OK: push, poi `gh workflow run aggiorna.yml`.
  - Expected: nel log nessun `::warning::tabelle dei calcoli`; `archivio/tabelle_calcoli.json` è online sul sito e la scheda ISTAT mostra la data.
- [ ] **Step 2:** aggiornare la memoria (nuovo file `calcoli-studio.md` + riga in `MEMORY.md`): cosa c'è, dove sono i file, lotti seguenti.
