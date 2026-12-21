// Prove del calcolo IMU: node --test scripts/test_calcoli_imu.mjs
// Norme lette sul testo vigente: L. 160/2019 art. 1 c. 740 (presupposto), 741 (definizioni), 745 (fabbricati),
// 746 (aree e terreni), 747 (riduzioni 50%), 748-754 (aliquote di base), 749 (detrazione 200), 760 (canone concordato 75%),
// 761 (mesi di possesso), 762 (rate 16/6 e 16/12). Arrotondamento all'euro: L. 296/2006 art. 1 c. 166.
// Codici tributo F24: risoluzione AdE 29/E del 29/5/2020.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const CIMU = require('../sito/pagina/calcoli_imu.js');

const fab = (o = {}) => ({ uso: 'fabbricato', cat: 'A', rendita: 1000, aliquota: 1.06, quota: 100, mesi: 12, ...o });

test('base imponibile fabbricato gruppo A: rendita × 1,05 × 160', () => {
  const r = CIMU.calcola({ anno: 2026, immobili: [fab()] });
  assert.equal(r.ok, true);
  assert.equal(r.righe[0].base, 168000);
});

test('moltiplicatori del comma 745 per categoria', () => {
  const m = c => CIMU.calcola({ anno: 2026, immobili: [fab({ cat: c, rendita: 100 })] }).righe[0].base;
  assert.equal(m('A'), 16800);
  assert.equal(m('A10'), 8400);
  assert.equal(m('B'), 14700);
  assert.equal(m('C1'), 5775);
  assert.equal(m('C2'), 16800);
  assert.equal(m('C3'), 14700);
  assert.equal(m('D'), 6825);
  assert.equal(m('D5'), 8400);
});

test('imposta di un altro fabbricato: base × aliquota × quota × mesi/12', () => {
  // 168.000 × 1,06% = 1.780,80 ; al 50% per 6 mesi: 445,20
  const r = CIMU.calcola({ anno: 2026, immobili: [fab({ quota: 50, mesi: 6 })] });
  assert.equal(r.righe[0].imposta, 445.2);
  assert.equal(r.codici.find(c => c.codice === '3918').annuo, 445);
});

test('abitazione principale di lusso: aliquota 0,6%, detrazione 200 per l\'intero anno', () => {
  const r = CIMU.calcola({ anno: 2026, immobili: [fab({ uso: 'ab_lusso', cat: 'A', rendita: 2000, aliquota: 0.6 })] });
  // 2.000 × 1,05 × 160 = 336.000 ; × 0,6% = 2.016 ; − 200 = 1.816
  assert.equal(r.righe[0].base, 336000);
  assert.equal(r.detrazione, 200);
  assert.equal(r.codici.find(c => c.codice === '3912').annuo, 1816);
});

test('detrazione proporzionale ai mesi e alla quota di destinazione, mai oltre l\'imposta', () => {
  const r = CIMU.calcola({ anno: 2026, immobili: [fab({ uso: 'ab_lusso', rendita: 2000, aliquota: 0.6, mesi: 6, quotaDest: 50 })] });
  assert.equal(r.detrazione, 50);
  const piccola = CIMU.calcola({ anno: 2026, immobili: [fab({ uso: 'ab_lusso', cat: 'C6', rendita: 1, aliquota: 0.5 })] });
  assert.equal(piccola.codici[0].annuo, 0);
});

test('pertinenze dell\'abitazione di lusso: detrazione una sola volta sul totale', () => {
  const r = CIMU.calcola({ anno: 2026, immobili: [
    fab({ uso: 'ab_lusso', rendita: 2000, aliquota: 0.6 }),
    fab({ uso: 'ab_lusso', cat: 'C6', rendita: 100, aliquota: 0.6, pertinenza: true })] });
  // 2.016 + 100×1,05×160×0,6% = 100,80 → 2.116,80 − 200 = 1.916,80 → 1.917
  assert.equal(r.detrazione, 200);
  assert.equal(r.codici.find(c => c.codice === '3912').annuo, 1917);
});

test('fabbricato D: quota allo Stato 0,76% e incremento al comune', () => {
  const r = CIMU.calcola({ anno: 2026, immobili: [fab({ cat: 'D', rendita: 10000, aliquota: 1.0 })] });
  // 10.000 × 1,05 × 65 = 682.500 ; Stato 0,76% = 5.187 ; totale 1,0% = 6.825 ; comune 1.638
  assert.equal(r.righe[0].base, 682500);
  assert.equal(r.codici.find(c => c.codice === '3925').annuo, 5187);
  assert.equal(r.codici.find(c => c.codice === '3930').annuo, 1638);
});

test('riduzione al 50% per fabbricato storico e per comodato', () => {
  const r = CIMU.calcola({ anno: 2026, immobili: [fab({ riduzione: 'storico' })] });
  assert.equal(r.righe[0].imposta, 890.4);
  const c = CIMU.calcola({ anno: 2026, immobili: [fab({ riduzione: 'comodato' })] });
  assert.equal(c.righe[0].imposta, 890.4);
});

test('inagibile: riduzione solo nei mesi indicati', () => {
  // 12 mesi di possesso, 4 mesi inagibile: 8 mesi interi + 4 mesi a metà = 10 mesi equivalenti
  const r = CIMU.calcola({ anno: 2026, immobili: [fab({ riduzione: 'inagibile', mesiRiduzione: 4 })] });
  assert.equal(r.righe[0].imposta, 1484);
});

test('canone concordato: imposta al 75% (comma 760)', () => {
  const r = CIMU.calcola({ anno: 2026, immobili: [fab({ concordato: true })] });
  assert.equal(r.righe[0].imposta, 1335.6);
});

test('terreno agricolo: reddito dominicale × 1,25 × 135', () => {
  const r = CIMU.calcola({ anno: 2026, immobili: [{ uso: 'terreno', reddito: 200, aliquota: 0.76, quota: 100, mesi: 12 }] });
  assert.equal(r.righe[0].base, 33750);
  assert.equal(r.codici.find(c => c.codice === '3914').annuo, 257); // 256,50 → per eccesso
});

test('terreno esente (comma 758) e abitazione principale non di lusso: imposta zero', () => {
  const t = CIMU.calcola({ anno: 2026, immobili: [{ uso: 'terreno', reddito: 200, aliquota: 0.76, quota: 100, mesi: 12, esente: true }] });
  assert.equal(t.totale, 0);
  const a = CIMU.calcola({ anno: 2026, immobili: [fab({ uso: 'ab_principale' })] });
  assert.equal(a.totale, 0);
});

test('area fabbricabile: valore venale × aliquota', () => {
  const r = CIMU.calcola({ anno: 2026, immobili: [{ uso: 'area', valore: 100000, aliquota: 1.06, quota: 100, mesi: 12 }] });
  assert.equal(r.codici.find(c => c.codice === '3916').annuo, 1060);
});

test('acconto e saldo: acconto = metà con le aliquote dell\'anno prima, saldo a conguaglio', () => {
  const r = CIMU.calcola({ anno: 2026, immobili: [fab({ rendita: 100, aliquota: 1.0, aliquotaPrec: 0.9 })] });
  // base 16.800 ; annuo 1,0% = 168 ; acconto (0,9% = 151,20 → metà 75,60 → 76) ; saldo 168 − 76 = 92
  const c = r.codici[0];
  assert.equal(c.annuo, 168);
  assert.equal(c.acconto, 76);
  assert.equal(c.saldo, 92);
  assert.equal(r.scadenze.acconto, '2026-06-16');
  assert.equal(r.scadenze.saldo, '2026-12-16');
});

test('arrotondamento all\'euro: 0,49 per difetto, 0,50 per eccesso', () => {
  assert.equal(CIMU.euro(10.49), 10);
  assert.equal(CIMU.euro(10.5), 11);
});

test('avvisi: aliquota oltre i limiti di legge e quota Stato D sotto lo 0,76%', () => {
  const a = CIMU.calcola({ anno: 2026, immobili: [fab({ uso: 'ab_lusso', aliquota: 0.9 })] });
  assert.ok(a.avvisi.some(x => /0,6/.test(x)));
  const d = CIMU.calcola({ anno: 2026, immobili: [fab({ cat: 'D', aliquota: 0.5 })] });
  assert.ok(d.avvisi.some(x => /0,76/.test(x)));
});

test('dati non validi: nessun calcolo', () => {
  assert.equal(CIMU.calcola({ anno: 2026, immobili: [] }).ok, false);
  assert.equal(CIMU.calcola({ anno: 2026, immobili: [fab({ rendita: NaN })] }).ok, false);
  assert.equal(CIMU.calcola({ anno: 2026, immobili: [fab({ mesi: 13 })] }).ok, false);
  assert.equal(CIMU.calcola({ anno: 2026, immobili: [fab({ quota: 0 })] }).ok, false);
});
