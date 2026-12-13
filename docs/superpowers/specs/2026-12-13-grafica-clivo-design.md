# Nuova grafica "stile Clivo" per la banca dati – progetto breve

## Perché
L'utente vuole una grafica "pulita e tecnologica", ispirata al modello Clivo di codeandchill.store (visto nell'anteprima del reel). La usano lui e i colleghi ogni giorno per lavorare: conta la densità ordinata più dell'effetto vetrina. Ha scelto la bozza A (`bozze-grafica/index.html`).

## Obiettivi
- Stessa grafica sul sito (Cloudflare) e sulla pagina claude.ai: un solo `index.html`, con le stesse modifiche nei due posti.
- Aspetto:
  - sfondo grigio chiarissimo azzurrato e riquadri bianchi molto arrotondati (18 px) con ombre leggere;
  - testo e accento quasi neri, tocchi pastello per le categorie;
  - tema scuro con le stesse forme.
- Navigazione:
  - barra in alto con le sezioni principali a pillola (la pillola attiva è nera), la ricerca e il pulsante del tema;
  - colonna nera sottile a sinistra con le icone di tutte le sezioni, che si allarga mostrando i nomi;
  - su telefono la colonna sparisce e restano le pillole scorrevoli.
- Home come "cruscotto":
  - saluto con la data di aggiornamento;
  - quattro cifre: atti, novità della settimana, notizie di oggi, prossima scadenza;
  - ultime notizie, prossime scadenze e il riquadro per la domanda alla Chat AI.

## Cosa non si fa
- Funzioni, dati, testi delle sezioni e regole sui contenuti restano come sono: cambia solo l'aspetto.
- Non si copia nulla del codice né della grafica di Clivo, che è un modello a pagamento: solo l'ispirazione (colori, forme, disposizione).
- Niente librerie nuove né animazioni pesanti (Clivo usa GSAP).

## Cosa sarebbe un fallimento
- Una sezione che smette di funzionare, la Chat AI su claude.ai compresa.
- Testi poco leggibili nel tema scuro.
- Scorrimento orizzontale su telefono.
- Il sito o la pagina che si allontanano tra loro.

## Approcci considerati
1. **Nuova pelle sulla pagina esistente (scelto).**
   - Si cambiano le variabili di colore e forma in `:root`, che quasi tutto il CSS già usa.
   - Il menu laterale attuale (`nav.tabs`, con icone SVG) diventa la colonna nera a icone.
   - Si aggiunge una piccola barra a pillole in alto.
   - La Home si riscrive come cruscotto riusando le funzioni che ci sono già: renderHome e le scadenze.

   Tocca poco codice e il rischio è basso.
2. **Riscrivere tutta l'interfaccia.** Darebbe più libertà, ma con 9 sezioni e più di 3.000 righe il rischio di rompere funzioni è alto e la modifica non si può fare con sostituzioni puntuali sulla pagina claude.ai. Scartato.
3. **Grafica nuova solo sul sito.** Scartato dall'utente (passo 3): raddoppierebbe ogni modifica futura.

## Decisioni prese con l'utente
- Uso: lavoro quotidiano.
- Stile: Clivo.
- Posto: sito e pagina claude.ai.
- Bozza: A, con colonna nera.

## Lasciato a chi costruisce
- Quali sezioni vanno nelle pillole in alto. Proposta: Home, Indice, Archivio, Novità, Notizie, Scadenze, Fai una domanda / Chat AI. Le altre restano solo nella colonna.
- Le tinte pastello precise per le fonti (variabili `--f-*`), purché leggibili in tutti e due i temi.
- Le cifre "novità della settimana" e "notizie di oggi" si calcolano dai dati già caricati (DOCS e le notizie). Se un dato manca, la cifra non si mostra.
- Le modifiche si fanno con sostituzioni puntuali, come prevede la skill pagina-banca-dati. Si prova in locale su computer, telefono e tema scuro; poi si pubblica su claude.ai e sul sito.

## Decisioni finali (13/12/2026, dopo l'anteprima)

- Approvata dall'utente dopo l'anteprima locale con i dati veri.
- Colori: neutri (nero #14161c come colore principale), nessun colore d'accento aggiuntivo.
- Animazioni aggiunte su richiesta, solo CSS e poche righe di script, spente con "riduci animazioni":
  comparsa a cascata dei riquadri della Home, numeri che contano fino al valore (solo la prima volta),
  riquadri che si sollevano al passaggio del mouse, dissolvenza al cambio di sezione.
- Pillole in alto: Home, Indice, Archivio, Novità, Notizie, Scadenze, Chat AI ("Fai una domanda" sul sito); nascoste sotto 960px, dove resta il menu in alto ricolorato.
- KPI: atti in archivio, notizie della settimana in corso (da lunedì), notizie dell'ultimo giorno disponibile, prossima scadenza.
- Dalla Home sono stati tolti il titolo di presentazione, la griglia delle otto sezioni e il blocco "Solo fonti ufficiali".
- Pubblicato su claude.ai come versione 1797157131-e600 e sul sito con lo stesso insieme di modifiche.
