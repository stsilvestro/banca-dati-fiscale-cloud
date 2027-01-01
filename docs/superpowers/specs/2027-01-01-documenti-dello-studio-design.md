# Documenti dello studio nella banca dati — disegno breve

Data: 1/1/2027. Richiesta dell'utente: «possiamo inserire un riquadro da qualche parte dove posso caricare miei documenti a supporto della banca dati?», poi «il riquadro sul sito fai solo il pulsante carica documenti, seleziono il documento da caricare e una volta fatto mi dai esito documento caricato».

## Scopo
L'utente carica dal sito documenti suoi (appunti, circolari dello studio, guide, pareri) e la Chat AI e il connettore li trovano insieme a norme e prassi, citandoli come «Documento dello studio».

## Obiettivi
- Sul sito (area riservata), un riquadro con il solo pulsante «Carica documenti»: si sceglie il file, parte il caricamento, compare l'esito «Documento caricato» (o un errore chiaro).
- Dalla notte successiva il documento è cercabile (cerca_atti / leggi_atto) con tipo «Documento dello studio», separato da norma e prassi.

## Non obiettivi
- Nessun elenco né gestione dei documenti sul sito (voluto dall'utente: solo il pulsante).
- Nessuna disponibilità immediata: entrano con il giro notturno.
- Niente dati dei clienti: materiale di studio soltanto (l'indice sta sul sito dietro password). Il riquadro lo ricorda in una riga.

## Anti-obiettivi
- Dare al sito accesso a tutto il Google Drive dell'utente.
- Un documento dello studio presentato come norma o prassi.

## Approcci
1. **Parcheggio su Cloudflare KV + giro notturno (scelto, scelta di Claude).** Il sito riceve il file (funzione protetta dal login esistente) e lo mette in uno spazio KV del progetto. Il primo giro della notte lo preleva, lo salva su Drive nella cartella «Documenti dello studio», lo toglie dal parcheggio, estrae il testo (OCR per le scansioni, già presente) e lo inserisce nel database. Gratuito, senza carta di credito; limite 25 MB per file.
2. Caricamento diretto su Google Drive dal sito: serve mettere nel sito un accesso a tutto il Drive. Scartato (anti-obiettivo).
3. Spazio R2 di Cloudflare: richiede di registrare un metodo di pagamento sull'account. Scartato per ora.

## Decisioni
- Formati: PDF, Word (.docx), testo; altro rifiutato con messaggio.
- Per togliere un documento: cancellarlo dalla cartella Drive «Documenti dello studio»; la notte dopo sparisce dalla banca dati.
- Esito mostrato: «Documento caricato: <nome>. Entrerà nella banca dati con l'aggiornamento di stanotte.»
- Se il token Cloudflare non permette di creare lo spazio KV, l'utente dovrà ampliarne i permessi (i segreti li inserisce solo lui).

## Lasciato a chi costruisce
Nomi dei file e delle funzioni, aspetto del riquadro nello stile dell'area riservata, prove automatiche.
