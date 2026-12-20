# Interessi legali e ravvedimento — piano

> Esecuzione nativa in questa sessione (superpowers:executing-plans), ramo `strumenti-interessi-ravvedimento`.

**Goal:** due voci in Strumenti, «Interessi legali» e «Ravvedimento operoso», con calcolo provato e prospetto PDF.
**Spec:** `docs/superpowers/specs/2026-12-20-strumenti-interessi-ravvedimento-design.md`

## Global Constraints

- Tutto nel browser; stile della pagina; testi in italiano; mai dati inventati; norme come lette nello spec.
- Riferimento del cliente mai salvato; prospetto con `CDP.prospettoHTML`; nota finale del modello comune.
- Commit con l'identità dello studio e il trailer Co-Authored-By; niente `graphify-out/`.

## Review Focus

1. Violazione prima del 1/9/2024 sanata nel 2027: regole precedenti + avviso sulla norma transitoria.
2. Ritardo a cavallo di anni con tassi diversi (2026 1,6% → 2027 3,4%).
3. Anno senza tasso legale (es. 2028): nessun calcolo, messaggio chiaro.
4. Termine della dichiarazione indicato: 1/8 fino a quel giorno anche oltre l'anno.
5. Importi scritti con il punto delle migliaia o la virgola ("1.000,50").

### Task 1: modulo `sito/pagina/calcoli_interessi.js` (CINT)

- Produces: `CINT.interessiLegali({capitale, da, a, tassoFisso}, tassoAnno)` →
  `{ok, righe:[{anno, giorni, tasso, interessi}], totale, montante}` | `{ok:false, errore}`;
  `CINT.ravvedimento({imposta, scadenza, versamento, termineDichiarazione}, tassoAnno)` →
  `{ok, giorni, nuovo, frazione, base, perc, sanzione, interessi, righe, totale, disciplina:'tu'|'vigente'|'previgente', avvisi}`.
- Test `scripts/test_calcoli_interessi.mjs` (node --test), casi:
  - 1.000 € dal 31/12/2025 al 31/12/2026 → 16,00; dal 1/7/2026 al 1/7/2027 → 8,02 (183 giorni) + 16,95 (182 giorni) = 24,98;
  - anno 2028 senza tasso → errore «Tasso legale 2028 non disponibile»; con tasso fisso → calcola;
  - ravvedimento 1.000 €, regole dal 1/9/2024: 2 giorni → 1,67; 30 → 12,50; 31 → 13,89; 91 → 31,25; 366 → 35,71;
  - regole precedenti: 2 giorni → 2,00; 731 giorni → 50,00;
  - termine dichiarazione 30/4/2027, scadenza 16/3/2026, versamento 20/3/2027 → 1/8 = 31,25 (senza termine 35,71);
  - interessi scadenza 16/6/2026, versamento 16/7/2026 → 1,32; totale 1.013,82;
  - violazione 2023 sanata nel 2027 → disciplina 'previgente' e avviso; versamento 2027 regole nuove → 'tu';
  - errori: imposta 0, versamento non successivo alla scadenza.

### Task 2: due voci in Strumenti con prospetto

- `banca-dati.html`: pulsanti `data-tool="interessi"` «Interessi legali» e `data-tool="ravvedimento"` «Ravvedimento operoso»
  dopo quelli delle locazioni; viste nel blocco CD; `cdOut`/`cdStampa` per tipo; Excel del ravvedimento con le formule
  (compreso il termine della dichiarazione), generato dal risultato di `CINT`.
- Verifica nel browser (server `sito-pagina`): numeri del Task 1, prospetto in stampa, nessun errore in console.

### Task 3: revisione finale (self-review) e richiesta di pubblicazione all'utente.
