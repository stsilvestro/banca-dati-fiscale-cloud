# Strumenti rifatti, lotto 1: interessi legali e ravvedimento — progetto breve

Data: 20/12/2026 · Stato: approvato in chat («Sì, parti da lì»)

## Perché

Gli strumenti tolti da Strumenti il 20/12 (dentro «Fogli di calcolo» e «Calcoli e verifiche») tornano uno per voce,
rifatti con il metodo dei Calcoli dello studio (modulo puro con prove, norme rilette sul testo vigente, prospetto PDF).
Questo lotto: **interessi legali** e **ravvedimento operoso per omesso o tardivo versamento**. Prima degli altri perché
dal 1° gennaio 2027 le sanzioni passano al testo unico D.Lgs. 173/2024.

Cambia il progetto `2026-12-20-calcoli-studio-design.md`, che aveva tra i non obiettivi «rifare gli strumenti già presenti»:
su scelta dell'utente (opzione B) questi lotti vengono prima di IMU e IRPEF.

## Approcci

- A. Rimetterli com'erano, uno per voce: veloce, ma senza prove, prospetto né norme rilette.
- **B. Rifarli con il metodo nuovo (scelto dall'utente).**

## Cosa fa

- **Interessi legali** tra due date: capitale, data iniziale, data finale, tasso fisso facoltativo. Interesse semplice,
  anno di 365 giorni, ripartito per anno con il tasso legale di ciascun anno (tabella `TASSI_STORICI` della pagina).
  Se manca il tasso di un anno e non c'è un tasso fisso: non calcola.
- **Ravvedimento** per omesso o tardivo versamento: imposta, scadenza, data del versamento; facoltativo il termine di
  presentazione della dichiarazione relativa all'anno della violazione (per la riduzione a 1/8 o a 1/7).
  Sanzione ridotta, interessi legali giorno per giorno, totale. Resta il download Excel con le formule.
- Ognuno ha la sua voce in Strumenti e il pulsante «Prospetto PDF» (modello comune `CDP`).

## Regole verificate (testo vigente, 20/12/2026)

- D.Lgs. 173/2024: art. 102 «si applicano a decorrere dal 1° gennaio 2027»; art. 101 abroga dal 2027 il D.Lgs. 471/1997
  e gli artt. 1-18 del D.Lgs. 472/1997. Ravvedimento: art. 14 (1/10 entro 30 giorni; 1/9 entro 90; 1/8 entro il termine
  della dichiarazione dell'anno o un anno; 1/7 oltre; interessi al tasso legale giorno per giorno, c. 4).
  Omesso versamento: art. 38 c. 1 (25%; metà entro 90 giorni; 1/15 per giorno entro 15 giorni).
- Violazioni commesse **prima del 1° settembre 2024**: restano le regole precedenti (D.Lgs. 87/2024, art. 5, non abrogato
  dal testo unico): 30%, 15% entro 90 giorni, 1% al giorno entro 14; riduzioni 1/10, 1/9, 1/8, 1/7 entro due anni, 1/6 oltre
  (scheda «Ravvedimento» dell'Agenzia delle Entrate, d23026).
- Versamenti fino al 31/12/2026: si citano D.Lgs. 472/1997 art. 13 e D.Lgs. 471/1997 art. 13; dal 2027 il testo unico.
- Tasso legale 2027 3,40% (D.M. 14/12/2026).

## Non obiettivi

- Casi nuovi (dichiarazione tardiva, infedele, cumulo giuridico, ravvedimento parziale, codici tributo).
- Interessi moratori delle transazioni commerciali (lotto «Finanza»).

## Lasciato al costruttore

Nomi interni, casi di prova (verificabili sulla scheda dell'Agenzia o a mano).
