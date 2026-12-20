// Prove del calendario delle Scadenze: node --test scripts/test_scadenze.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const SD_STUDIO = require('../sito/pagina/scadenze_studio.js');

const MATERIE = ['red', 'iva', 'lav', 'loc', 'alt'];
const TIPI = ['V', 'D', 'C', 'I', 'X'];

test('regole valide', () => {
  assert.ok(SD_STUDIO.length >= 36);
  const ids = new Set();
  for (const r of SD_STUDIO) {
    assert.ok(r.id && !ids.has(r.id), `id doppio o mancante: ${r.id}`);
    ids.add(r.id);
    assert.ok(r.t && r.s, `${r.id}: titolo o testo mancante`);
    assert.ok(r.giorno === 'fine' || (Number.isInteger(r.giorno) && r.giorno >= 1 && r.giorno <= 31), `${r.id}: giorno`);
    assert.ok(MATERIE.includes(r.m), `${r.id}: materia ${r.m}`);
    assert.ok(TIPI.includes(r.a), `${r.id}: tipo ${r.a}`);
    assert.match(r.c, /^[A-I]+$/, `${r.id}: categorie`);
    assert.equal(typeof r.sempre, 'boolean', `${r.id}: sempre`);
    assert.ok(r.fonte && r.fonte.length > 5, `${r.id}: fonte mancante`);
    if (r.mesi) assert.ok(r.mesi.every(m => m >= 1 && m <= 12), `${r.id}: mesi`);
    if (r.eccezioni) assert.ok(Object.keys(r.eccezioni).every(m => !r.mesi || r.mesi.includes(Number(m))), `${r.id}: eccezioni fuori dai mesi`);
  }
});

test('sempre solo per INPS/INAIL/CCIAA/IMU', () => {
  for (const r of SD_STUDIO.filter(r => r.sempre)) {
    assert.match(r.id, /^(inps|inail|cciaa|imu)-/, r.id);
  }
});

test('regola mensile divisa tra IVA e contributi INPS', () => {
  const iva = SD_STUDIO.find(r => r.id === 'iva-mensile');
  const inps = SD_STUDIO.find(r => r.id === 'inps-mensile');
  assert.equal(iva.sempre, false);
  assert.equal(inps.sempre, true);
  assert.equal(inps.c, 'BCDEG');
  assert.deepEqual(inps.eccezioni, { 8: 20 });
  assert.deepEqual(iva.eccezioni, { 8: 20 });
});
