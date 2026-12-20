// Prove di interessi legali e ravvedimento: node --test scripts/test_calcoli_interessi.mjs
// Ravvedimento: D.Lgs. 173/2024 artt. 14 e 38 (dal 1/1/2027); D.Lgs. 472/1997 art. 13 e D.Lgs. 471/1997 art. 13
// (fino al 31/12/2026); violazioni prima del 1/9/2024: regole precedenti (D.Lgs. 87/2024 art. 5), percentuali
// della scheda «Ravvedimento» dell'Agenzia delle Entrate. Interessi: art. 1284 c.c., 365 giorni.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const CINT = require('../sito/pagina/calcoli_interessi.js');

const TASSI = { 2023: 5, 2024: 2.5, 2025: 2, 2026: 1.6, 2027: 3.4 };
const tasso = y => TASSI[y];

// ---------------------------------------------------------------- interessi legali
test('interessi: un anno intero al 1,6%', () => {
  const r = CINT.interessiLegali({ capitale: 1000, da: '2025-12-31', a: '2026-12-31' }, tasso);
  assert.equal(r.ok, true);
  assert.equal(r.totale, 16);
  assert.equal(r.montante, 1016);
  assert.deepEqual(r.righe.map(x => [x.anno, x.giorni, x.tasso]), [[2026, 365, 1.6]]);
});

test('interessi: a cavallo di due anni con tassi diversi', () => {
  const r = CINT.interessiLegali({ capitale: 1000, da: '2026-07-01', a: '2027-07-01' }, tasso);
  assert.deepEqual(r.righe.map(x => [x.anno, x.giorni]), [[2026, 183], [2027, 182]]);
  assert.equal(r.righe[0].interessi, 8.02);
  assert.equal(r.righe[1].interessi, 16.95);
  assert.equal(r.totale, 24.98);
});

test('interessi: anno senza tasso legale → nessun calcolo', () => {
  const r = CINT.interessiLegali({ capitale: 1000, da: '2027-06-01', a: '2028-02-01' }, tasso);
  assert.equal(r.ok, false);
  assert.match(r.errore, /Tasso legale 2028 non disponibile/);
});

test('interessi: con tasso fisso calcola anche senza tabella', () => {
  const r = CINT.interessiLegali({ capitale: 1000, da: '2027-06-01', a: '2028-02-01', tassoFisso: 2 }, tasso);
  assert.equal(r.ok, true);
  assert.equal(r.totale, Math.round(1000 * 2 * 245 / 36500 * 100) / 100);
});

test('interessi: dati mancanti o date al contrario', () => {
  assert.equal(CINT.interessiLegali({ capitale: 0, da: '2026-01-01', a: '2026-02-01' }, tasso).ok, false);
  assert.equal(CINT.interessiLegali({ capitale: 1000, da: '2026-02-01', a: '2026-01-01' }, tasso).ok, false);
});

// ---------------------------------------------------------------- ravvedimento
const rav = (x = {}) => CINT.ravvedimento({ imposta: 1000, scadenza: '2026-06-16', versamento: '2026-06-18', ...x }, tasso);
const dopo = (iso, g) => { const d = new Date(iso + 'T00:00:00Z'); d.setUTCDate(d.getUTCDate() + g); return d.toISOString().slice(0, 10); };

test('ravvedimento, regole dal 1/9/2024: percentuali della scheda dell\'Agenzia', () => {
  const s = '2026-03-16';
  for (const [g, sanz] of [[2, 1.67], [14, 11.67], [15, 12.5], [30, 12.5], [31, 13.89], [90, 13.89], [91, 31.25], [366, 35.71]]) {
    const r = rav({ scadenza: s, versamento: dopo(s, g) });
    assert.equal(r.ok, true, `${g} giorni`);
    assert.equal(r.giorni, g);
    assert.equal(r.nuovo, true);
    assert.equal(r.sanzione, sanz, `${g} giorni`);
  }
});

test('ravvedimento, violazioni prima del 1/9/2024: regole precedenti', () => {
  const s = '2024-03-18';
  for (const [g, sanz] of [[2, 2], [30, 15], [90, 16.67], [365, 37.5], [730, 42.86], [731, 50]]) {
    const r = rav({ scadenza: s, versamento: dopo(s, g) });
    assert.equal(r.nuovo, false);
    assert.equal(r.sanzione, sanz, `${g} giorni`);
  }
});

test('ravvedimento: termine della dichiarazione → 1/8 fino a quel giorno', () => {
  const base = { scadenza: '2026-03-16', versamento: '2027-03-20' };
  assert.equal(rav(base).sanzione, 35.71);
  const r = rav({ ...base, termineDichiarazione: '2027-04-30' });
  assert.equal(r.frazione, '1/8');
  assert.equal(r.sanzione, 31.25);
  assert.equal(rav({ ...base, termineDichiarazione: '2027-03-19' }).frazione, '1/7');
});

test('ravvedimento: interessi e totale', () => {
  const r = rav({ scadenza: '2026-06-16', versamento: '2026-07-16' });
  assert.equal(r.interessi, 1.32);
  assert.equal(r.sanzione, 12.5);
  assert.equal(r.totale, 1013.82);
});

test('ravvedimento: disciplina secondo la data del versamento', () => {
  assert.equal(rav({ scadenza: '2026-06-16', versamento: '2026-12-21' }).disciplina, 'vigente');
  assert.equal(rav({ scadenza: '2026-11-16', versamento: '2027-01-15' }).disciplina, 'tu');
  const p = rav({ scadenza: '2023-06-16', versamento: '2027-01-15' });
  assert.equal(p.disciplina, 'previgente');
  assert.ok(p.avvisi.some(a => /prima del 1° settembre 2024/.test(a)));
});

test('ravvedimento: tasso mancante → nessun calcolo', () => {
  const r = rav({ scadenza: '2027-11-16', versamento: '2028-01-20' });
  assert.equal(r.ok, false);
  assert.match(r.errore, /Tasso legale 2028 non disponibile/);
});

test('ravvedimento: errori sui dati', () => {
  assert.equal(rav({ imposta: 0 }).ok, false);
  assert.equal(rav({ versamento: '2026-06-16' }).ok, false);
  assert.equal(rav({ scadenza: 'x' }).ok, false);
});
