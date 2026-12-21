// Prove del calcolo IRPEF: node --test scripts/test_calcoli_irpef.mjs
// Norme lette sul testo vigente: TUIR art. 11 (scaglioni), 12 (familiari), 13 (lavoro), 15 (oneri 19%),
// 16-ter (limite oneri oltre 75.000), L. 207/2024 c. 4-9 (somma e ulteriore detrazione), L. 199/2025 (33% dal 2026),
// D.Lgs. 360/1998 art. 1 (addizionale comunale), D.Lgs. 446/1997 art. 50 (regionale).
// Esempi della circolare AdE 6/E del 29/5/2025 (riordino detrazioni) per il limite dell'art. 16-ter.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const CIRPEF = require('../sito/pagina/calcoli_irpef.js');

const base = (o = {}) => ({ anno: 2025, reddito: 30000, lavoro: { tipo: 'nessuno' }, ...o });

test('anno non gestito: rifiutato', () => {
  assert.equal(CIRPEF.calcola(base({ anno: 2024 })).ok, false);
  assert.equal(CIRPEF.calcola(base({ anno: 2027 })).ok, false);
});

test('scaglioni 2025: 23% / 35% / 43%', () => {
  assert.equal(CIRPEF.calcola(base({ reddito: 60000 })).imposta.lorda, 28000 * 0.23 + 22000 * 0.35 + 10000 * 0.43);
});

test('scaglioni 2026: secondo scaglione al 33%', () => {
  assert.equal(CIRPEF.calcola(base({ anno: 2026, reddito: 60000 })).imposta.lorda, 28000 * 0.23 + 22000 * 0.33 + 10000 * 0.43);
});

test('oneri deducibili riducono l\'imponibile ma non il reddito complessivo delle detrazioni', () => {
  const r = CIRPEF.calcola(base({ reddito: 30000, oneriDeducibili: 2000, lavoro: { tipo: 'dipendente', giorni: 365 } }));
  assert.equal(r.imposta.lorda, 6440);
  // detrazione sul reddito complessivo 30.000: 1.910 × 0,9091 + 65
  assert.equal(r.detrazioni.lavoro, 1801.38);
});

test('art. 13 c.1: dipendente, fasce', () => {
  const d = rc => CIRPEF.calcola(base({ reddito: rc, lavoro: { tipo: 'dipendente', giorni: 365 } })).detrazioni.lavoro;
  assert.equal(d(10000), 1955);
  assert.equal(d(20000), 2642.33);   // 1.910 + 1.190 × 0,6154
  assert.equal(d(39000), 955);       // 1.910 × 0,5
  assert.equal(d(60000), 0);
});

test('art. 13 c.1.1: +65 tra 25.000 (escluso) e 35.000 (compreso)', () => {
  const d = rc => CIRPEF.calcola(base({ reddito: rc, lavoro: { tipo: 'dipendente', giorni: 365 } })).detrazioni.lavoro;
  assert.equal(d(25000), 2184.65);
  assert.equal(d(25001), 2249.53);
  assert.equal(d(35000), 1367.24);
  assert.equal(d(35001), 1302.24);
});

test('art. 13: dipendente, rapportata ai giorni; minimo 690 / 1.380 (tempo determinato) dopo il rapporto', () => {
  const d = (giorni, td) => CIRPEF.calcola(base({ reddito: 3000, lavoro: { tipo: 'dipendente', giorni, tempoDeterminato: td } })).detrazioni.lavoro;
  assert.equal(d(365, false), 1955);
  assert.equal(d(200, false), 1071.23);   // 1.955 × 200/365, sopra il minimo
  assert.equal(d(100, false), 690);       // 535,62 < 690
  assert.equal(d(100, true), 1380);
});

test('art. 13 c.3: pensione, fasce, +50 tra 25.000 e 29.000', () => {
  const d = rc => CIRPEF.calcola(base({ reddito: rc, lavoro: { tipo: 'pensione', giorni: 365 } })).detrazioni.lavoro;
  assert.equal(d(8000), 1955);
  assert.equal(d(20000), 1214.93);
  assert.equal(d(26000), 878.76);
});

test('art. 13 c.5: autonomo/impresa, fasce e +50 tra 11.000 e 17.000', () => {
  const d = rc => CIRPEF.calcola(base({ reddito: rc, lavoro: { tipo: 'autonomo' } })).detrazioni.lavoro;
  assert.equal(d(5000), 1265);
  assert.equal(d(12000), 1093.99);
  assert.equal(d(30000), 454.55);
});

test('art. 13 c.6-bis: la detrazione usa il reddito al netto dell\'abitazione principale', () => {
  const a = CIRPEF.calcola(base({ reddito: 30000, abPrincipale: 5000, lavoro: { tipo: 'dipendente', giorni: 365 } }));
  const b = CIRPEF.calcola(base({ reddito: 25000, lavoro: { tipo: 'dipendente', giorni: 365 } }));
  assert.equal(a.detrazioni.lavoro, b.detrazioni.lavoro);
  assert.equal(a.imposta.lorda, 7140);   // l'imposta lorda si calcola su tutto il reddito
});

test('art. 12: coniuge a carico, fasce e maggiorazioni', () => {
  const d = rc => CIRPEF.calcola(base({ reddito: rc, coniuge: { mesi: 12 } })).detrazioni.coniuge;
  assert.equal(d(10000), 726.66);   // 800 − 110 × 0,6667
  assert.equal(d(20000), 690);
  assert.equal(d(30000), 710);      // 690 + 20
  assert.equal(d(60000), 345);
  assert.equal(d(80000), 0);
});

test('art. 12: figlio di 21-29 anni: 950 × (95.000 − RC)/95.000, rapporto a 4 decimali', () => {
  const r = CIRPEF.calcola(base({ reddito: 40000, figli: [{ mesi: 12, perc: 100 }] }));
  assert.equal(r.detrazioni.figli, Math.round(950 * 0.5789 * 100) / 100);
});

test('art. 12: due figli, il tetto 95.000 sale di 15.000 e la detrazione si divide al 50%', () => {
  const r = CIRPEF.calcola(base({ reddito: 50000, figli: [{ mesi: 12, perc: 50 }, { mesi: 6, perc: 100 }] }));
  const rapporto = Math.round((110000 - 50000) / 110000 * 10000) / 10000;
  assert.equal(r.detrazioni.figli, Math.round((950 * rapporto * 0.5 + 950 * rapporto * 0.5) * 100) / 100);
});

test('art. 12: ascendente convivente, 750 pro quota con rapporto su 80.000', () => {
  const r = CIRPEF.calcola(base({ reddito: 40000, ascendenti: [{ mesi: 12, quota: 50 }] }));
  assert.equal(r.detrazioni.ascendenti, Math.round(750 * 0.5 * 0.5 * 100) / 100);
});

test('L. 207/2024: somma non imponibile 7,1% / 5,3% / 4,8% fino a 20.000, mai dentro l\'imposta', () => {
  const s = (rc, lav) => CIRPEF.calcola(base({ reddito: rc, lavoro: { tipo: 'dipendente', giorni: 365, redditoLavoroDip: lav } })).somma;
  assert.equal(s(8000, 8000), 568);
  assert.equal(s(12000, 12000), 636);
  assert.equal(s(19000, 19000), 912);
  assert.equal(s(21000, 21000), 0);
});

test('L. 207/2024 c. 5: percentuale scelta sul reddito annualizzato, somma sul reddito effettivo', () => {
  // 100 giorni, reddito di lavoro 2.000 → annualizzato 7.300 → 7,1% di 2.000
  const r = CIRPEF.calcola(base({ reddito: 2000, lavoro: { tipo: 'dipendente', giorni: 100, redditoLavoroDip: 2000 } }));
  assert.equal(r.somma, 142);
});

test('L. 207/2024 c. 6: ulteriore detrazione 1.000 tra 20.000 e 32.000, poi decresce a 40.000', () => {
  const u = rc => CIRPEF.calcola(base({ reddito: rc, lavoro: { tipo: 'dipendente', giorni: 365 } })).detrazioni.ulteriore;
  assert.equal(u(20000), 0);
  assert.equal(u(25000), 1000);
  assert.equal(u(32000), 1000);
  assert.equal(u(36000), 500);
  assert.equal(u(41000), 0);
});

test('2026: anche la somma e l\'ulteriore detrazione si applicano', () => {
  assert.equal(CIRPEF.calcola(base({ anno: 2026, reddito: 25000, lavoro: { tipo: 'dipendente', giorni: 365 } })).detrazioni.ulteriore, 1000);
});

test('detrazioni limitate all\'imposta lorda (art. 11 c.3) e imposta netta mai negativa', () => {
  const r = CIRPEF.calcola(base({ reddito: 6000, lavoro: { tipo: 'dipendente', giorni: 365 }, coniuge: { mesi: 12 } }));
  assert.equal(r.imposta.lorda, 1380);
  assert.equal(r.imposta.netta, 0);
  assert.equal(r.detrazioniUsate <= 1380, true);
});

test('art. 15 c.1 lett. c: spese sanitarie oltre la franchigia di 129,11 al 19%', () => {
  const r = CIRPEF.calcola(base({ reddito: 40000, oneri: { sanitarie: 1129.11 } }));
  assert.equal(r.detrazioni.oneri, 190);
});

test('art. 15 lett. b: interessi mutuo abitazione principale, massimo 4.000, al 19%', () => {
  const r = CIRPEF.calcola(base({ reddito: 40000, oneri: { mutuoAbPrinc: 5000 } }));
  assert.equal(r.detrazioni.oneri, 760);
});

test('art. 15 c.3-bis: oltre 120.000 gli altri oneri al 19% scalano, sanitarie e mutuo no', () => {
  const r = CIRPEF.calcola(base({ reddito: 150000, oneri: { altri19: 1000, sanitarie: 129.11 + 1000 } }));
  // altri: 190 × (240.000−150.000)/120.000 = 142,5; sanitarie 190 in pieno; il limite 16-ter esclude le sanitarie
  assert.equal(r.detrazioni.oneri, 142.5 + 190);
});

test('art. 16-ter: esempio 4 della circolare 6/E (150.000, tre figli: limite 8.000)', () => {
  const r = CIRPEF.calcola(base({ reddito: 150000, nFigliCarico: 3, oneri: { altri19: 3000, mutuoAbPrinc: 2000, mutuoDopo2024: true, partiti26: 0 } }));
  assert.equal(r.limite16ter, 8000);
});

test('art. 16-ter: coefficienti 0,50 / 0,70 / 0,85 / 1 e importi base 14.000 / 8.000', () => {
  const l = (rc, n, dis) => CIRPEF.calcola(base({ reddito: rc, nFigliCarico: n, figlioDisabile: dis })).limite16ter;
  assert.equal(l(80000, 0), 7000);
  assert.equal(l(80000, 1), 9800);
  assert.equal(l(80000, 2), 11900);
  assert.equal(l(80000, 3), 14000);
  assert.equal(l(80000, 1, true), 14000);
  assert.equal(l(110000, 0), 4000);
  assert.equal(l(70000, 0), null);
});

test('art. 16-ter: mutuo contratto fino al 2024 escluso dal computo, dopo il 2024 incluso', () => {
  const x = ante => CIRPEF.calcola(base({ reddito: 80000, nFigliCarico: 0, oneri: { mutuoAbPrinc: 4000, altri19: 9000, mutuoDopo2024: !ante } })).detrazioni.oneri;
  assert.equal(x(true), Math.round((4000 + 7000) * 0.19 * 100) / 100 + 0);   // limite 7.000 sugli altri, mutuo fuori
  assert.equal(x(false), Math.round(7000 * 0.19 * 100) / 100);               // limite 7.000 su mutuo + altri
});

test('2026: oltre 200.000 la detrazione degli oneri al 19% (escluse le sanitarie) scende di 440', () => {
  const o = anno => CIRPEF.calcola(base({ anno, reddito: 210000, oneri: { altri19: 100000 } })).detrazioni.oneri;
  assert.equal(o(2025), 190);   // limite 4.000 (8.000 × 0,50) × 19% × (240.000 − 210.000)/120.000
  assert.equal(o(2026), 0);
});

test('addizionale regionale e comunale a scaglioni; dovute solo se l\'imposta netta è positiva', () => {
  const r = CIRPEF.calcola(base({ reddito: 30000, regionale: [{ fino: 15000, aliquota: 1.23 }, { fino: null, aliquota: 1.73 }], comunale: { scaglioni: [{ fino: null, aliquota: 0.8 }] } }));
  assert.equal(r.addizionali.regionale, Math.round((15000 * 0.0123 + 15000 * 0.0173) * 100) / 100);
  assert.equal(r.addizionali.comunale, 240);
  const z = CIRPEF.calcola(base({ reddito: 6000, lavoro: { tipo: 'dipendente', giorni: 365 }, comunale: { scaglioni: [{ fino: null, aliquota: 0.8 }] } }));
  assert.equal(z.imposta.netta, 0);
  assert.equal(z.addizionali.comunale, 0);
});

test('addizionale comunale: soglia di esenzione, sopra la soglia si applica a tutto il reddito', () => {
  const c = rc => CIRPEF.calcola(base({ reddito: rc, comunale: { scaglioni: [{ fino: null, aliquota: 0.8 }], soglia: 10000 } })).addizionali.comunale;
  assert.equal(c(10000), 0);
  assert.equal(c(20000), 160);
});

test('l\'addizionale usa l\'imponibile al netto degli oneri deducibili', () => {
  const r = CIRPEF.calcola(base({ reddito: 30000, oneriDeducibili: 5000, comunale: { scaglioni: [{ fino: null, aliquota: 1 }] } }));
  assert.equal(r.addizionali.comunale, 250);
});

test('risultato: totale = netta + addizionali; avvisi sempre presenti', () => {
  const r = CIRPEF.calcola(base({ reddito: 30000, comunale: { scaglioni: [{ fino: null, aliquota: 0.8 }] } }));
  assert.equal(r.totale, Math.round((r.imposta.netta + r.addizionali.comunale + r.addizionali.regionale) * 100) / 100);
  assert.equal(r.avvisi.length > 0, true);
});

test('dati non validi: errore, non risultato', () => {
  assert.equal(CIRPEF.calcola(base({ reddito: -1 })).ok, false);
  assert.equal(CIRPEF.calcola(base({ reddito: 'x' })).ok, false);
  assert.equal(CIRPEF.calcola(base({ oneriDeducibili: 40000 })).ok, false);
});
