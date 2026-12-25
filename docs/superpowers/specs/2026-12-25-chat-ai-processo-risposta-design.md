# Chat AI: nuovo processo di risposta (design breve)

Data: 25/12/2026. Approvato dall'utente («Procedi come proponi»).
Riguarda solo la pagina claude.ai (artifact 65ff2540…, `index.html`), non il sito.

## Perché
Oggi la risposta la scrive Perplexity (con ricerca web) oppure Claude (solo banca dati).
Ne vengono due stili diversi e la regola «niente a memoria» vale solo per Claude.
Il linguaggio e l'ordine di affidabilità delle fonti non sono definiti.
L'utente vuole risposte affidabili e sempre uguali nella forma, qualunque modalità scelga.

## Obiettivi
- Una sola AI scrive sempre la risposta: Claude.
- Perplexity diventa un ricercatore sul web: trova pagine e le passa a Claude con il loro link, senza scrivere la risposta.
- Guida di linguaggio fissa nelle regole di chi scrive.
- Ordine di affidabilità delle fonti scritto nelle regole.
- Risposta essenziale di base, con un pulsante «Approfondisci» sotto ogni risposta.
- Le «Domande di prova» già presenti usano lo stesso scrittore, così misurano la chat vera.

## Non obiettivi
- Nessun cambio al bibliotecario (fase 1), ai controlli dopo la risposta, ai modelli di studio, al sito.
- Nessuna nuova capacità dichiarata: si usano gli stessi strumenti Perplexity già consentiti.
- Non si reintroducono funzioni rifiutate (es. «Documenti da chiedere al cliente»).

## Anti-obiettivi
- Claude che usa la memoria per norme, importi, aliquote, date.
- Risposte più lunghe o più confuse di oggi.
- Perdere la scelta delle modalità web (rapida, Pro ragionamento, Pro approfondita), del periodo e dei siti.

## Approcci considerati
1. **Perplexity ricercatore, Claude scrittore (scelto).** Stile unico e regola «solo fonti ricevute» sempre valida; un passaggio in più, quindi qualche secondo in più.
2. Lasciare Perplexity scrittore e dargli le stesse regole di Claude: meno lavoro, ma Perplexity non garantisce di rispettarle e lo stile resta diverso.
3. Togliere Perplexity: più semplice, ma si perde il controllo degli aggiornamenti sul web.

## Design
- **Fase 1** invariata: il bibliotecario cerca nella banca dati.
- **Fase 2, solo se è scelta una modalità web:** Perplexity riceve la domanda e le fonti della banca dati con regole da ricercatore: non rispondere; cerca su fonti ufficiali aggiornamenti, modifiche o chiarimenti successivi; per ogni pagina trovata riporta cosa dice (fedelmente, con date e numeri come scritti) e la citazione. Le citazioni diventano codici [w1], [w2]… come oggi. Restano filtri per siti e periodo.
- **Fase 3 (o 2 senza web):** Claude scrive con: regole attuali di forma (In breve, ipotesi, passi, prova così, domande correlate, chiarimenti) + guida di linguaggio + ordine di affidabilità + «usa solo le fonti ricevute: banca dati, pagine web trovate, documenti allegati».
- **Guida di linguaggio:** italiano semplice e professionale; frasi brevi; termini tecnici spiegati alla prima occorrenza; niente formule di cortesia; risposta essenziale (di norma entro circa 300 parole, escluse le righe finali) salvo richiesta di approfondire o confronto che richieda più spazio.
- **Ordine di affidabilità:** norma vigente; poi prassi (la più recente prevale; prassi anteriore a una modifica della norma va segnalata come da verificare); poi giurisprudenza; poi notizie; poi pagine web. Indicare la data di prassi, notizie e pagine. Se una fonte web contraddice la banca dati, dirlo esplicitamente.
- **Se Perplexity non risponde:** nota visibile e risposta di Claude con la sola banca dati (come oggi).
- **Indicatore delle fasi:** 3 passi con il web (banca dati, web, scrittura), 2 senza.
- **Pulsante «Approfondisci»** sotto ogni risposta completa: invia «Approfondisci la risposta precedente…» come nuova domanda nella stessa chat.

## Lasciato a chi costruisce
Testi esatti delle regole, posizione del pulsante tra quelli esistenti, nomi delle funzioni.
