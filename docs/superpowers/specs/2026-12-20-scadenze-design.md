# Pagina Scadenze: calendario del mese con tutte le materie

Data: 20/12/2026. Stato: approvato dall'utente il 20/12/2026.

## Perché

La pagina Scadenze dell'area riservata (`sito/pagina/banca-dati.html`, vista `#scadenze`) oggi elenca 24 scadenze fisse scritte nella pagina,
pensate solo per le società di capitali con esercizio solare, senza filtri e senza proroghe. Lo studio segue **tutti i tipi di clienti** e vuole uno
scadenzario completo, **di tutte le materie**, da consultare ogni giorno partendo dal **calendario del mese**.

## Decisioni dell'utente

1. Aprendo la pagina si vede il **calendario del mese**, nella forma **«calendario grande»**: il mese a tutta pagina (lunedì-domenica), frecce per cambiare mese,
   clic su un giorno per leggere sotto il dettaglio.
2. **Tutte le materie** e **tutti i tipi di clienti**.
3. **Tutte le scadenze, con i filtri** (non una selezione delle principali).
4. Filtro per **tipo di cliente** (i tipi dello Scadenzario dell'Agenzia), non per singolo cliente. Il singolo cliente si potrà aggiungere più avanti.
5. La bozza della pagina mostrata il 20/12 va bene così (vedi «Come si vede»).
6. Approccio **A**: Scadenzario dell'Agenzia per i mesi pubblicati, **calendario dello studio** per i mesi che l'Agenzia non ha ancora pubblicato.

## Approcci considerati

- **A · Agenzia + calendario dello studio per i mesi futuri (scelto).** Le voci dell'Agenzia, scaricate ogni notte, per i mesi pubblicati
  (di solito il mese in corso e il successivo); per i mesi dopo, le scadenze principali con le date ordinarie, segnate come provvisorie.
  Pro: si programma con mesi di anticipo. Contro: le provvisorie sono meno complete e non conoscono le proroghe.
- **B · Solo Agenzia.** Il calendario si ferma all'ultimo mese pubblicato. Tutto ufficiale, metà del lavoro, ma si vede solo 1-2 mesi avanti.
- **Scartato: regole scritte a mano nella pagina per tutte le materie** (come oggi, ma centinaia di voci): niente proroghe, troppi errori possibili.

## Fonte dei dati

### Scadenzario fiscale dell'Agenzia delle Entrate (pubblico, gratuito)

Verificato il 20/12/2026 su `https://www1.agenziaentrate.gov.it/servizi/scadenzario/main.php`:

- elenco dei mesi pubblicati: dal 2012 a **gennaio 2027** (l'Agenzia pubblica 1-2 mesi avanti);
- conteggi per giorno e tipologia in JSON dal portale (`.../p_p_resource_id=/scadenzario/scadenze`): utile per capire quali giorni sono cambiati;
- pagina del giorno `main.php?op=2&entroil=GG-MM-AAAA&vista=0` (10 voci per pagina, parametro `npag`; filtro `cat_contrib` con lettere A-I);
  ogni voce ha titolo, tipologia (Irpef, Iva, ritenute, ecc.), descrizione breve e link alla scheda `op=4&chi=…&cosa=…&come=…`;
- scheda della voce (`op=4`): Chi, Cosa, Modalità, Codici tributo, Tipologie tributi, **Categorie contribuenti**;
- macro-tipologie: Versamenti, Dichiarazioni, Comunicazioni, Richieste/domande/Istanze, Adempimenti contabili, Ravvedimento;
- volumi: il 16 dicembre 2026 ha 132 voci; un mese tipico 150-300.
- le pagine sono in Latin-1 / Windows-1252.

Tipi di cliente (dall'Agenzia): A dipendenti e pensionati; B imprenditori, artigiani, commercianti; C professionisti e lavoratori autonomi;
D società di persone; E società di capitali ed enti commerciali; F banche e intermediari; G enti non commerciali; H amministrazioni dello Stato; I altri soggetti.

### Calendario dello studio (scritto nel repository)

Serve a due cose:
- **mesi non ancora pubblicati dall'Agenzia:** le scadenze principali con le date ordinarie e lo slittamento al primo giorno lavorativo
  (come oggi), segnate «provvisoria, in attesa dello Scadenzario dell'Agenzia»;
- **sempre, anche nei mesi pubblicati:** le materie che l'Agenzia non copre: **INPS** (artigiani e commercianti, Gestione separata, dipendenti),
  **INAIL**, **Camera di commercio** (diritto annuale, deposito del bilancio), **IMU**.

Contenuto: le 24 regole attuali, allargate a persone fisiche, forfettari, professionisti e società di persone, più INPS, INAIL, Camera di commercio e IMU.
Ogni regola indica i tipi di cliente (lettere A-I), la materia e il tipo di adempimento. **Le norme si citano solo se verificate sul testo vigente della banca dati**;
se non verificata, la regola resta senza norma. Nessuna data o importo inventato.

## Come si vede (bozza approvata)

```
Scadenze
Tipo di cliente [Tutti ▾]   Materia: ■ Imposte sui redditi ■ IVA ■ Ritenute e lavoro ■ Tributi locali e registro ■ Altri adempimenti
Tipo: Versamenti · Dichiarazioni · Comunicazioni · Istanze
‹ Novembre        Dicembre 2026        Gennaio ›     [Oggi] [Stampa il mese]
lun  mar  mer                         gio ...
          16  134                     (in ogni cella: il totale e un numero colorato per materia)
              59 · 17 · 31 · 1 · 26
Mercoledì 16 dicembre · 134 scadenze
▾ IVA (17)
   Versamento dell'IVA mensile · Versamento
   descrizione dell'Agenzia
   Scheda dell'Agenzia ↗   Chiedi all'AI   Cerca in archivio
▸ Ritenute e lavoro (31)   ▸ Imposte sui redditi (59) ...
Nota: sabati e festivi in grigio; controlla sempre la scheda ufficiale prima di comunicare una data al cliente.
```

- Oggi evidenziato; sabati e festivi in grigio.
- All'apertura: mese in corso, giorno selezionato = oggi, oppure il primo giorno con scadenze da oggi in avanti.
- Filtri: tipo di cliente (menu, sempre in vista), materie (5 pulsanti colorati, ognuno si accende e si spegne), tipo di adempimento (4 pulsanti).
  Numeri delle celle e dettaglio seguono i filtri.
- Dettaglio del giorno: gruppi per materia chiusi, si aprono con un clic. Ogni voce: titolo, tipo di adempimento, descrizione;
  collegamenti «Scheda dell'Agenzia ↗» (voci dell'Agenzia), «Chiedi all'AI» (stesso schema della rivista: `claude.ai/artifact/…#chat?q=`),
  «Cerca in archivio» (ricerca dell'archivio della banca dati con il titolo).
- Voci provvisorie e voci dello studio con un'etichetta che lo dice.
- In testa: fonte e data dell'ultimo aggiornamento dello Scadenzario.
- Stampa del mese con lo stesso metodo del Notiziario.
- Stile site123, come il resto dell'area riservata.

## Gruppi di materie (proposta, colori)

| Gruppo | Tipologie dell'Agenzia | Dallo studio |
|---|---|---|
| Imposte sui redditi | Irpef, Ires, Irap, addizionali, cedolare secca, imposte sostitutive, dichiarazioni Irpef/Ires/Irap | – |
| IVA | Iva, Intra | – |
| Ritenute e lavoro | ritenute, 770 | INPS, INAIL |
| Tributi locali e registro | imposta di registro | IMU |
| Altri adempimenti | altro, comunicazioni, istanze, adempimenti contabili, ravvedimento | Camera di commercio |

Le tipologie che l'Agenzia aggiungerà in futuro finiscono in «Altri adempimenti».

## Come funziona dietro

- Nuovo script `scripts/scadenzario.py`, eseguito nel workflow `aggiorna.yml` (passo «Dati del sito», sia la notte sia alle 7:30):
  - scarica i mesi pubblicati dall'Agenzia dal mese precedente in poi;
  - riusa i dati già scaricati (copia su Drive nel motore) e scarica solo i giorni cambiati e le schede nuove;
  - va piano (circa una richiesta al secondo) e si ferma dopo un tempo massimo;
  - se l'Agenzia non risponde, tiene i dati della notte prima e lo segnala nel log, senza fermare il sito.
- Risultato in `archivio/` del sito (entra così anche in `pagina_archivio.tar` e nella pubblicazione rapida `pubblica_sito.yml`).
- Il calendario dello studio è un file nel repository; la pagina unisce le due fonti. Nei mesi pubblicati dall'Agenzia restano solo le voci
  dello studio delle materie che l'Agenzia non copre (INPS, INAIL, Camera di commercio, IMU); le voci fiscali provvisorie spariscono, così non ci sono doppioni.
- Le date dell'Agenzia sono già spostate al primo giorno lavorativo; lo slittamento si calcola solo per le voci dello studio.
- Cruscotto («Prossime scadenze») e Home mostrano le prossime scadenze **principali** del calendario dello studio (non le 130 voci del 16),
  con il link al calendario: così non devono caricare i dati dell'Agenzia. (Scelta mia.)
- La pagina claude.ai (solo Chat AI) non si tocca.

## Obiettivi e limiti

- Obiettivo: aprire la pagina e vedere subito cosa scade nel mese, per tipo di cliente, con il link ufficiale.
- Non obiettivi (per ora): filtro per singolo cliente, avvisi via mail, scadenze nella rivista.
- Da evitare: date inventate o norme non verificate; una pagina lenta (i dati vanno caricati solo quando si apre Scadenze);
  un sito non pubblicato perché l'Agenzia non risponde.

## Scelte lasciate a chi costruisce

- Formato e nome del file dei dati (compresso come gli altri file dell'archivio).
- Quanti mesi passati tenere (proposta: 12).
- Come mostrare una cella con molte materie su schermi piccoli.
- Testo dell'etichetta delle voci provvisorie.

## Scelte mie, da controllare

- I cinque gruppi di materie e i loro colori.
- Il filtro per tipo di adempimento.
- I pulsanti «Oggi» e «Stampa il mese».
- I tre collegamenti per ogni voce.
- Scadenze dello studio anche nei mesi pubblicati per INPS, INAIL, Camera di commercio e IMU.
- Quale giorno è selezionato all'apertura.
