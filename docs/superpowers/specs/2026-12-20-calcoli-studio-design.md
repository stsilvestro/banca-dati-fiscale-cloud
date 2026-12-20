# Calcoli dello studio (gruppo 2) — progetto

Data: 20/12/2026 · Stato: da approvare

## Perché

Lo studio vuole strumenti di calcolo interni, dentro il sito della banca dati, al posto di servizi esterni a pagamento
(l'elenco di partenza sono le schermate degli strumenti Trovanorma in `Documents\strumenti.docx`, gruppo 2:
calcoli fiscali, del lavoro e patrimoniali). Li usano il titolare e i collaboratori nel lavoro quotidiano.
Il risultato di ogni calcolo deve diventare un **prospetto PDF** che serve sia al cliente sia al fascicolo.

## Obiettivi

- 11 strumenti nella sezione Strumenti del sito, accanto a «Calcoli e verifiche».
- Risultato subito a schermo; pulsante «Prospetto PDF» che apre la stampa del browser («Salva come PDF»).
- Prospetto in due parti: **pagina per il cliente** (risultato, cosa fare, spiegazione semplice) e **dettaglio tecnico**
  (dati inseriti, tabelle usate, formula e passaggi, norme con link al testo vigente, data di aggiornamento delle tabelle).
  Chiude sempre con: «Calcolo indicativo, da verificare dal professionista sul caso concreto.»
- Tabelle ufficiali aggiornate ogni notte in cloud, con la data di aggiornamento visibile.

## Non obiettivi

- Gli altri gruppi (strumenti sui file, termini e scadenze, atti e compensi): progetti separati, dopo questo.
- Salvare i calcoli nelle Pratiche o altrove: il campo «Cliente / riferimento» non viene salvato.
- PDF scaricato direttamente con un componente apposito (possibile più avanti, senza rifare i calcoli).
- Rifare gli strumenti già presenti (interessi legali, ravvedimento, IVA, ritenuta, forfetario).

## Anti-obiettivi (sarebbe un fallimento anche se funziona)

- Un numero calcolato con una tabella inventata, vecchia senza avviso o presa da fonte non ufficiale.
- Dati del cliente che escono dal PC (nessun invio a server, nessun calcolo in cloud).
- Testi, descrizioni, impaginazione o prompt copiati da Trovanorma.
- Nome o dati dello studio nel sito pubblico o nel repository.

## Vincoli

- Tutto nel browser; stile site123 obbligatorio, come il resto del sito; interfaccia e testi in italiano.
- Mai inventare dati: ogni aliquota, coefficiente, soglia o importo fisso viene da una fonte ufficiale letta;
  ogni norma citata va letta sul testo vigente prima di scriverla (e va segnalato se abrogata o sostituita).
- Fonti solo pubbliche e gratuite; download solo in cloud (nessuno scaricamento dal PC).
- Intestazione dello studio inserita una volta dall'utente e salvata **solo nel browser** (localStorage).

## Approcci considerati

- **A. Stampa del browser (scelto dall'utente).** Il pulsante applica uno stile di stampa e chiama la stampa, come già
  fanno Scadenze (`body.sdp`) e Notiziario (`body.nzp`) in `banca-dati.html`. Nessuna libreria, stessa grafica dello
  schermo. Costo: un passaggio «Salva come PDF» e margini del browser da impostare una volta.
- B. Componente PDF nel browser (download diretto, impaginazione fissa): pagina più pesante, prospetto disegnato due
  volte, stile site123 difficile da tenere uguale. Scartato per ora.
- C. PDF generato in cloud: i dati del cliente uscirebbero dal PC. Scartato.

## Come è fatto (deciso)

- **Calcoli** in file JavaScript separati, uno per lotto (es. `sito/pagina/calcoli_locazioni.js`), con funzioni pure
  senza accesso alla pagina, provate con `node --test` come `scadenze.js` / `scripts/test_scadenze.mjs`.
  Le prove usano casi con risultato verificato a mano o su un esempio ufficiale (guida, circolare, esempio ISTAT).
- **Interfaccia**: una nuova voce in Strumenti («Calcoli dello studio», nome modificabile) con le schede degli
  strumenti; ogni scheda: modulo dati → risultato a schermo → pulsante «Prospetto PDF». Campo libero
  «Cliente / riferimento» non salvato.
- **Prospetto**: un unico modello di stampa comune a tutti gli strumenti (intestazione, titolo e data, pagina cliente,
  dettaglio tecnico, nota finale); ogni strumento fornisce solo i contenuti.
- **Tabelle**: uno script in cloud, eseguito dal lavoro notturno già esistente (`.github/workflows/aggiorna.yml`),
  scarica le tabelle dalle fonti ufficiali e scrive un file in `archivio/` letto dalla pagina, come lo scadenzario.
  Ogni tabella porta fonte e data. Se una tabella manca o è più vecchia del suo periodo normale di aggiornamento,
  lo strumento lo dice; se manca il dato necessario, non calcola.

## Lotti e ordine

Ogni lotto inizia con un breve controllo con l'utente su dati richiesti e limiti dello strumento, poi si costruisce.

1. **Locazioni**: adeguamento ISTAT del canone; imposta di registro sui contratti di locazione.
2. **IMU**.
3. **IRPEF**.
4. **Lavoro**: netto e costo del dipendente; rivalutazione del TFR; rimborso chilometrico ACI.
5. **Patrimonio**: imposte di successione e quote ereditarie; usufrutto e nuda proprietà.
6. **Finanza**: interessi di mora; piano di ammortamento e tasso soglia.

## Fonti dei dati per strumento

| Strumento | Tabella | Fonte ufficiale | Aggiornamento |
|---|---|---|---|
| Adeguamento ISTAT, TFR | Indici FOI senza tabacchi | ISTAT | mensile |
| Registro locazioni | Aliquote e minimi della Tariffa | DPR 131/1986 vigente (Normattiva) | quando cambia la norma |
| IMU | Aliquote del comune | Prospetto aliquote del comune sul portale MEF (link già prodotto da `link_comune_imu` in `scripts/fonti.py`) | annuale |
| IRPEF | Scaglioni e detrazioni; addizionale comunale | TUIR vigente; elenchi MEF già nella banca dati (aliquote addizionale comunale strutturate) | annuale |
| IRPEF | Addizionale regionale | portale MEF / leggi regionali | annuale |
| Netto e costo dipendente | Aliquote contributive, detrazioni | INPS, TUIR vigente | annuale |
| Rimborso ACI | Costi chilometrici | Tabelle ACI pubblicate ogni anno | annuale |
| Successione | Aliquote e franchigie | D.Lgs. vigente sull'imposta di successione | quando cambia la norma |
| Usufrutto | Tasso legale e coefficienti | Decreto MEF sul tasso legale; prospetto dei coefficienti | annuale |
| Interessi di mora | Tasso BCE di riferimento | MEF / Banca d'Italia | semestrale |
| Tasso soglia | TEGM per categoria | Banca d'Italia (rilevazione trimestrale) | trimestrale |

Gli estremi esatti delle norme si individuano e si leggono sul testo vigente all'inizio di ogni lotto; qui non sono
citati apposta.

## Note emerse

- **IMU**: la banca dati ha gli estremi delle delibere comunali ma **non le aliquote IMU in forma di numeri**.
  Lo strumento chiederà l'aliquota all'utente e offrirà il link al prospetto del comune sul portale MEF.
  (Correzione di quanto detto in chat: solo l'addizionale comunale IRPEF ha le aliquote già leggibili.)
- `TASSI_LEGALI` e `TASSI_STORICI` sono oggi scritti dentro `banca-dati.html`: il tasso legale serve anche a usufrutto
  e interessi; il costruttore li riusa invece di duplicarli.

## Lasciato al costruttore

- Nomi dei file, struttura interna del modulo di stampa, nome esatto delle funzioni.
- Formato del file delle tabelle in `archivio/` (seguendo il modello dello scadenzario).
- Scelta dei casi di prova, purché con risultato verificabile su fonte.
