// Prove del simulatore forfetario e del confronto forfetario/ordinario: node --test scripts/test_calcoli_forfetario.mjs
// Fonti: L. 190/2014 art. 1 c. 54, 64, 65, 71, 77; INPS circ. 14/2026 e 8/2026; TUIR artt. 11 e 13 c. 5 e 5-ter;
// acconti: scheda AdE «Imposte sui redditi», ris. 93/E/2019, istruzioni Redditi 2026 PF fasc. 2 (INPS - calcolo degli acconti).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const F = require('../sito/pagina/calcoli_forfetario.js');

test('contributi Gestione separata: 26,07% del reddito', () => {
  assert.equal(F.contributi({ reddito: 39000, gestione: 'gs', gsAliquota: 26.07 }).totale, 10167.3);
});

test('contributi Gestione separata: oltre il massimale di 122.295 non si paga', () => {
  assert.equal(F.contributi({ reddito: 150000, gestione: 'gs', gsAliquota: 26.07 }).totale, 31882.31);
});

test('contributi artigiani: fissi sul minimale + 24% oltre 18.808', () => {
  const c = F.contributi({ reddito: 30000, gestione: 'art' });
  assert.equal(c.fisso, 4521.36);
  assert.equal(c.variabile, 2686.08);
  assert.equal(c.totale, 7207.44);
});

test('contributi artigiani con riduzione del 35% (c. 77)', () => {
  const c = F.contributi({ reddito: 30000, gestione: 'art', riduzione: true });
  assert.equal(c.fisso, 2938.88);
  assert.equal(c.variabile, 1745.95);
});

test('contributi commercianti: 24,48% e un punto in più oltre 56.224', () => {
  const c = F.contributi({ reddito: 60000, gestione: 'com' });
  assert.equal(c.fisso, 4611.64);
  assert.equal(c.variabile, 10121.56);
});

test('acconti dell\'imposta: soglie di 51,65 e 257,52 euro', () => {
  assert.equal(F.accontiImposta(51.65).tipo, 'nessuno');
  assert.deepEqual(F.accontiImposta(200), { tipo: 'unico', prima: 0, seconda: 200 });
  assert.deepEqual(F.accontiImposta(257.52), { tipo: 'due', prima: 128.76, seconda: 128.76 });
});

test('simulatore, Gestione separata: contributi versati dedotti e acconti all\'80%', () => {
  const r = F.simula({ anno: 2027, ricavi: [50000, 50000, 50000], coef: 78, gestione: 'gs', gsAliquota: 26.07 });
  assert.equal(r.ok, true);
  assert.equal(r.anni[0].imposta, 5850);
  assert.equal(r.anni[1].versati, 18301.14);
  assert.equal(r.anni[1].imposta, 3104.83);
  const acc = r.eventi.filter(e => e.data === '2028-06-30' && /1° acconto/.test(e.cosa) && e.tipo === 'c');
  assert.equal(acc[0].importo, 4066.92);
});

test('simulatore, artigiani: acconti contributivi pari al 100% della quota oltre il minimale', () => {
  const r = F.simula({ anno: 2027, ricavi: [50000, 50000, 50000], coef: 40, gestione: 'art' });
  const acc = r.eventi.filter(e => e.tipo === 'c' && /acconto/.test(e.cosa) && e.data.startsWith('2028'));
  assert.deepEqual(acc.map(e => e.importo), [143.04, 143.04]);
});

test('simulatore: aliquota del 5% per le nuove attività (c. 65)', () => {
  const r = F.simula({ anno: 2027, ricavi: [20000, 0, 0], coef: 78, gestione: 'gs', gsAliquota: 26.07, start: true });
  assert.equal(r.anni[0].aliquota, 5);
  assert.equal(r.anni[0].imposta, 780);
});

test('simulatore: avvisi oltre 85.000 e oltre 100.000 euro', () => {
  const r = F.simula({ anno: 2027, ricavi: [90000, 110000, 0], coef: 78, gestione: 'gs', gsAliquota: 26.07 });
  assert.match(r.avvisi.join(' '), /85\.000/);
  assert.match(r.avvisi.join(' '), /100\.000/);
});

test('simulatore: dati non validi', () => {
  assert.equal(F.simula({ anno: 2027, ricavi: [-1, 0, 0], coef: 78, gestione: 'gs', gsAliquota: 26.07 }).ok, false);
  assert.equal(F.simula({ anno: 2027, ricavi: [1, 0, 0], coef: 120, gestione: 'gs', gsAliquota: 26.07 }).ok, false);
});

test('confronto: forfetario e ordinario con Gestione separata', () => {
  const r = F.confronto({ ricavi: 50000, coef: 78, aliquota: 15, costi: 10000, inpsAliquota: 26.07, addizionali: 2 });
  assert.equal(r.ok, true);
  assert.equal(r.forf.totale, 14492.21);
  assert.equal(r.ord.lorda, 6958.76);
  assert.equal(r.ord.detrazione, 464.27);
  assert.equal(r.ord.totale, 17513.93);
});

test('confronto: detrazione aumentata di 50 euro tra 11.000 e 17.000 (art. 13 c. 5-ter)', () => {
  const r = F.confronto({ ricavi: 15000, coef: 78, aliquota: 15, costi: 0, inpsAliquota: 0, addizionali: 0 });
  assert.equal(r.ord.detrazione, 992);
  assert.equal(r.ord.netta, 2458);
});
