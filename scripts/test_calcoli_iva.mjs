// Prove di IVA, scorporo e ritenuta d'acconto: node --test scripts/test_calcoli_iva.mjs
// IVA: D.P.R. 633/1972 art. 16 (22%; 4, 5, 10% per le tabelle A); base imponibile con la rivalsa art. 13.
// Ritenuta: D.P.R. 600/1973 art. 25 (lavoro autonomo, 20%) e art. 25-bis (provvigioni: 50% o 20% dell'importo).
// Rivalsa INPS 4% (L. 662/1996 art. 1 c. 212): messaggio INPS 7751/2012, soggetta a ritenuta e IVA.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const CIVA = require('../sito/pagina/calcoli_iva.js');

test('IVA: 1.000 al 22% = 220, totale 1.220', () => {
  const r = CIVA.iva({ imponibile: 1000, aliquota: 22 });
  assert.equal(r.ok, true);
  assert.equal(r.iva, 220);
  assert.equal(r.totale, 1220);
});

test('IVA: arrotonda al centesimo (33,33 al 22%)', () => {
  const r = CIVA.iva({ imponibile: 33.33, aliquota: 22 });
  assert.equal(r.iva, 7.33);
  assert.equal(r.totale, 40.66);
});

test('IVA: imponibile non valido o aliquota fuori da 0-100', () => {
  assert.equal(CIVA.iva({ imponibile: -1, aliquota: 22 }).ok, false);
  assert.equal(CIVA.iva({ imponibile: NaN, aliquota: 22 }).ok, false);
  assert.equal(CIVA.iva({ imponibile: 100, aliquota: 101 }).ok, false);
});

test('scorporo: 1.220 al 22% = 1.000 + 220', () => {
  const r = CIVA.scorporo({ totale: 1220, aliquota: 22 });
  assert.equal(r.imponibile, 1000);
  assert.equal(r.iva, 220);
});

test('scorporo: 100 al 22% = 81,97 + 18,03 (la somma torna al totale)', () => {
  const r = CIVA.scorporo({ totale: 100, aliquota: 22 });
  assert.equal(r.imponibile, 81.97);
  assert.equal(r.iva, 18.03);
});

test('scorporo: totale non valido', () => {
  assert.equal(CIVA.scorporo({ totale: 0, aliquota: 22 }).ok, false);
});

test('fattura lavoro autonomo con rivalsa 4%: ritenuta 20% su compenso + rivalsa', () => {
  const r = CIVA.fattura({ compenso: 1000, rivalsa: 4, aliquotaIva: 22, tipo: 'autonomo' });
  assert.equal(r.ok, true);
  assert.equal(r.rivalsa, 40);
  assert.equal(r.imponibile, 1040);
  assert.equal(r.iva, 228.8);
  assert.equal(r.totale, 1268.8);
  assert.equal(r.baseRitenuta, 1040);
  assert.equal(r.ritenuta, 208);
  assert.equal(r.netto, 1060.8);
});

test('fattura senza rivalsa: ritenuta sul solo compenso', () => {
  const r = CIVA.fattura({ compenso: 1000, rivalsa: 0, aliquotaIva: 22, tipo: 'autonomo' });
  assert.equal(r.totale, 1220);
  assert.equal(r.ritenuta, 200);
  assert.equal(r.netto, 1020);
});

test('provvigioni: ritenuta 23% sul 50% dell\'importo', () => {
  const r = CIVA.fattura({ compenso: 1000, rivalsa: 0, aliquotaIva: 22, tipo: 'provv50' });
  assert.equal(r.baseRitenuta, 500);
  assert.equal(r.ritenuta, 115);
  assert.equal(r.netto, 1105);
});

test('provvigioni con dipendenti o terzi: ritenuta 23% sul 20% dell\'importo', () => {
  const r = CIVA.fattura({ compenso: 1000, rivalsa: 0, aliquotaIva: 22, tipo: 'provv20' });
  assert.equal(r.baseRitenuta, 200);
  assert.equal(r.ritenuta, 46);
});

test('fattura: compenso non valido, tipo sconosciuto, rivalsa diversa da 0 e 4', () => {
  assert.equal(CIVA.fattura({ compenso: 0, rivalsa: 0, aliquotaIva: 22, tipo: 'autonomo' }).ok, false);
  assert.equal(CIVA.fattura({ compenso: 100, rivalsa: 0, aliquotaIva: 22, tipo: 'x' }).ok, false);
  assert.equal(CIVA.fattura({ compenso: 100, rivalsa: 3, aliquotaIva: 22, tipo: 'autonomo' }).ok, false);
});
