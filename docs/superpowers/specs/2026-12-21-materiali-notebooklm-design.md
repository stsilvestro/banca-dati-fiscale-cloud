# Materiali NotebookLM su richiesta — progetto

Data: 21/12/2026 · Approvato dall'utente in chat («Sì, va bene»).

## Perché
L'utente vuole, quando lo chiede, i materiali di NotebookLM (report, presentazione, ecc.) su un quesito fatto alla Chat AI del sito o su un articolo del sito. I materiali sono **solo per lui**.

## Obiettivi
- Nella Chat AI (pagina su claude.ai, slug 65ff2540-746a-4702-8b96-2ffc91efc736), sotto ogni risposta, pulsante **«Materiali NotebookLM»**.
- Al clic: elenco dei nove materiali, tutti spuntati di default, l'utente toglie quelli che non vuole e conferma.
  - report, presentazione, mappa mentale, audio, video, infografica, tabella dati, flashcard, quiz.
- Alla conferma la pagina:
  - invia domanda, risposta e atti citati come fonte testo a un taccuino **privato** del mese, «Quesiti – <mese> <anno>», creandolo se manca;
  - avvia la generazione di ciascun materiale scelto;
  - mostra il link al taccuino e, per ogni materiale, lo stato: avviato, oppure non avviato perché il limite è raggiunto (con l'ora in cui si azzera, se NotebookLM la fornisce) o per errore.
- Sul sito (`sito/pagina/banca-dati.html`), sotto ogni articolo (articoli dello studio e uscite del «Quotidiano dello Studio»), un pulsante **«Materiali NotebookLM»**. Apre la Chat AI con l'articolo indicato. La chat ne legge il testo e propone lo stesso elenco. Gli articoli vanno nel taccuino «Articoli – <mese> <anno>».

## Non obiettivi / anti-obiettivi
- **Nessun automatismo.** Parte solo dal clic dell'utente: niente coda, niente attività pianificate, niente riprova automatica.
- Nessun taccuino pubblico e nessun link sul sito ai materiali.
- Nessun pulsante nei profili dei clienti.
- La generazione non si avvia mai senza la conferma dell'elenco.

## Vincoli
- NotebookLM si raggiunge solo con il connettore claude.ai «ExtendLM Gemini Notebook», che richiede il browser con l'estensione ExtendLM attiva e il login. Se l'estensione è scollegata (`extension_status`), la chat lo dice e non fa nulla.
- Account: si usano `extension_connection` e `auth_user_id` restituiti da `list_notebook_users`, senza indovinarli. Con più account, la scelta è dell'utente e viene ricordata.
- La pagina su claude.ai si modifica **solo con `edit_version`**. La capacità `mcp` va dichiarata prima di pubblicare il codice che la usa. Va aggiunto il server «ExtendLM Gemini Notebook», solo con i tool necessari, ai due server già dichiarati (Perplexity MCP e Banca dati fiscale di studio).
- I nomi e gli argomenti dei tool vanno letti con `describeTool` o osservati in una chiamata reale, mai indovinati.
- Valori dai connettori mostrati con textContent o escape.
- Stile site123 obbligatorio. Interfaccia in italiano.
- Ogni pubblicazione (pagina claude.ai, merge in main) richiede l'OK esplicito dell'utente.
- Nota privacy, da mostrare una volta nell'elenco: domanda e risposta vanno sull'account Google dell'utente. Se contengono dati di clienti, l'utente lo sa prima di confermare.

## Approcci considerati
- **A. La chat lancia tutto in automatico dopo ogni risposta.** Scartato: l'utente vuole avviarlo lui.
- **B. Attività pianificata sul PC.** Scartato: è automatica, consuma la quota Claude e serve il PC acceso.
- **C. (Scelto) Pulsante su richiesta.** Le chiamate a NotebookLM partono dal codice della pagina, quindi senza consumo AI aggiuntivo.

Per il testo degli articoli (dietro l'accesso del sito, quindi non leggibile dalla pagina claude.ai né da NotebookLM via URL):
- **Scelto, decisione mia:** nuovo tool `leggi_articolo` nel connettore della banca dati (`sito/functions/mcp/[[percorso]].js`). Legge con `env.ASSETS` l'articolo dello studio (`articoli/<id>.html`, solo testo) o l'uscita della rivista (`rivista/<data>.json`). Il pulsante del sito apre la chat con `#chat?art=<id>`.
- **Scartati:**
  - testo nell'indirizzo, perché fragile sugli articoli lunghi;
  - copia negli appunti, perché scomoda.

## Lasciato a chi costruisce
- Il formato del testo della fonte: titolo, domanda, risposta e atti citati con link.
- L'aspetto del pannello, nello stile delle altre finestre della chat.
- Le opzioni di generazione (lingua italiana, formato predefinito) secondo quanto offrono i tool.
