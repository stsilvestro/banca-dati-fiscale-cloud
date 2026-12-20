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

// ---------------------------------------------------------------- logica del calendario (scadenze.js)
const SDZ = require('../sito/pagina/scadenze.js');
const iso = d => SDZ.iso(d);
const studio = anno => SDZ.espandi(SD_STUDIO, anno);
const agzVoce = (d, k, extra = {}) => ({ d, k, t: 'Voce ' + k, tp: ['Iva'], m: 'iva', a: 'V', c: 'BC', s: '', ...extra });

test('lavorativo', () => {
  assert.equal(iso(SDZ.lavorativo(new Date(2027, 0, 16))), '2027-01-18');   // sabato
  assert.equal(iso(SDZ.lavorativo(new Date(2026, 11, 26))), '2026-12-28');  // Santo Stefano di sabato
  assert.equal(iso(SDZ.lavorativo(new Date(2027, 2, 29))), '2027-03-30');   // Pasquetta 2027
  assert.equal(iso(SDZ.lavorativo(new Date(2027, 2, 31))), '2027-03-31');   // mercoledì qualunque
  assert.ok(SDZ.festivi(2027).has('2027-03-29'));
});

test('espandi', () => {
  const iva = studio(2027).filter(v => v.id === 'iva-mensile');
  assert.equal(iva.length, 12);
  assert.ok(iva.some(v => v.d === '2027-08-20'));
  const gen = iva.find(v => v.d.startsWith('2027-01'));
  assert.match(gen.t, /dicembre/);
  assert.equal(gen.d, '2027-01-18');
  assert.match(gen.s, /sabato/);
  assert.ok(iva.every(v => v.studio === true && v.sempre === false && v.k));
  const lipe = studio(2027).find(v => v.id === 'lipe-4-trimestre');
  assert.equal(lipe.d, '2027-03-01');  // 28 febbraio 2027 è domenica
});

test('conteggi senza doppioni', () => {
  const c = SDZ.conta([agzVoce('2026-12-16', '1-2-3'), agzVoce('2026-12-16', '1-2-3')]);
  assert.equal(c.tot, 1);
  assert.equal(c.iva, 1);
  assert.equal(c.red, 0);
});

test('unisci mese pubblicato', () => {
  const agz = { mesi: ['2026-12'], ultimo_mese: '2027-01', voci: [agzVoce('2026-12-16', '1-2-3'), agzVoce('2026-12-16', '1-2-3')] };
  const M = SDZ.unisci(agz, studio(2026), new Date(2026, 11, 20));
  const g16 = M.get('2026-12-16');
  assert.equal(g16.filter(v => !v.studio).length, 1);   // doppia tolta
  assert.match(g16.find(v => !v.studio).link, /op=4&chi=1&cosa=2&come=3&entroil=16-12-2026/);
  assert.ok(g16.some(v => v.id === 'inps-mensile'));
  assert.ok(!g16.some(v => v.id === 'iva-mensile'));
  assert.ok(!M.get('2026-12-28')?.some(v => v.id === 'iva-acconto'));   // mese pubblicato: niente provvisorie
});

test('unisci mese parziale', () => {
  const agz = { mesi: ['2026-12', '2027-01'], ultimo_mese: '2027-01', voci: [agzVoce('2027-01-15', '4-5-6')] };
  const M = SDZ.unisci(agz, studio(2027), new Date(2026, 11, 20));
  const v18 = M.get('2027-01-18').find(v => v.id === 'iva-mensile');
  assert.ok(v18 && v18.provvisoria);
  assert.ok(!M.get('2027-01-15').some(v => v.provvisoria));
  assert.ok(M.get('2027-01-18').some(v => v.id === 'inps-mensile' && !v.provvisoria));
});

test('unisci senza dati Agenzia', () => {
  const M = SDZ.unisci(null, studio(2027), new Date(2026, 11, 20));
  const tutte = [...M.values()].flat();
  assert.ok(tutte.length > 0);
  assert.ok(tutte.filter(v => !v.sempre).every(v => v.provvisoria === true));
  assert.ok(tutte.filter(v => v.sempre).every(v => !v.provvisoria));
});

test('mesi oltre i pubblicati: solo studio, provvisorie', () => {
  const agz = { mesi: ['2026-12', '2027-01'], ultimo_mese: '2027-01', voci: [] };
  const feb = [...SDZ.unisci(agz, studio(2027), new Date(2026, 11, 20)).entries()]
    .filter(([d]) => d.startsWith('2027-02')).flatMap(([, v]) => v);
  assert.ok(feb.length > 0 && feb.every(v => v.studio));
  assert.ok(feb.some(v => v.id === 'iva-mensile' && v.provvisoria));
});

test('filtro cliente tiene le voci senza categorie', () => {
  const voci = [agzVoce('2026-12-16', '1-1-1', { c: '' }), agzVoce('2026-12-16', '2-2-2', { c: 'E' })];
  const f = SDZ.filtra(voci, { cliente: 'A', materie: new Set(['red', 'iva', 'lav', 'loc', 'alt']), tipi: new Set(['V', 'D', 'C', 'I']) });
  assert.equal(f.length, 1);
  assert.equal(f[0].k, '1-1-1');
  assert.equal(f[0].cat_ignote, true);
  const tutti = SDZ.filtra(voci, { cliente: '', materie: new Set(['iva']), tipi: new Set(['V', 'D', 'C', 'I']) });
  assert.equal(tutti.length, 2);
  assert.ok(!tutti[0].cat_ignote);
});

test('filtro tipi e materie', () => {
  const x = agzVoce('2026-12-16', '1-1-1', { a: 'X' });
  const tutteM = new Set(['red', 'iva', 'lav', 'loc', 'alt']);
  assert.equal(SDZ.filtra([x], { cliente: '', materie: tutteM, tipi: new Set(['V']) }).length, 0);
  assert.equal(SDZ.filtra([x], { cliente: '', materie: tutteM, tipi: new Set(['V', 'D', 'C', 'I']) }).length, 1);
  assert.equal(SDZ.filtra([x], { cliente: '', materie: new Set(['red']), tipi: new Set(['V', 'D', 'C', 'I']) }).length, 0);
});

test('prossime', () => {
  const oggi = new Date(2026, 11, 20);
  const L = SDZ.prossime([...studio(2026), ...studio(2027)], oggi, 60);
  assert.equal(L.length, 60);
  assert.ok(L[0].d >= '2026-12-20');
  for (let i = 1; i < L.length; i++) assert.ok(L[i - 1].d < L[i].d || (L[i - 1].d === L[i].d && L[i - 1].t.localeCompare(L[i].t) <= 0));
  assert.equal(SDZ.prossime(studio(2026), oggi, 3)[0].id, 'iva-acconto');
});
