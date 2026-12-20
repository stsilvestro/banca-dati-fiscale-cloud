// Prove dei calcoli delle locazioni: node --test scripts/test_calcoli_locazioni.mjs
// Registro: D.Lgs. 123/2025 (testo unico, dal 1/1/2027), Tariffa Parte I art. 5 e Note; artt. 17, 21, 44, 45.
// ISTAT: L. 392/1978 art. 32; cedolare secca D.Lgs. 23/2011 art. 3.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const CLOC = require('../sito/pagina/calcoli_locazioni.js');
const SDZ = require('../sito/pagina/scadenze.js');

// ---------------------------------------------------------------- adeguamento ISTAT
const FOI = { var12: { '2026-10': 1.2, '2026-11': -0.4 }, ultimo: '2026-11' };
const OGGI = '2026-12-20';
const ist = (x = {}) => CLOC.adeguamentoIstat({ canone: 12000, meseRif: '2026-10', percentuale: 75, uso: 'abitativo', cedolare: false, ...x }, FOI, OGGI);

test('ISTAT 75%', () => {
  const r = ist();
  assert.equal(r.ok, true);
  assert.equal(r.variazione, 1.2);
  assert.equal(r.applicata, 0.9);
  assert.equal(r.nuovoAnnuo, 12108);
  assert.equal(r.nuovoMensile, 1009);
  assert.deepEqual(r.avvisi, []);
});

test('ISTAT 100%', () => {
  assert.equal(ist({ percentuale: 100 }).nuovoAnnuo, 12144);
});

test('ISTAT variazione negativa', () => {
  const r = ist({ meseRif: '2026-11' });
  assert.equal(r.nuovoAnnuo, 11964);
  assert.ok(r.avvisi.some(a => /negativa/.test(a)));
});

test('ISTAT commerciale oltre il 75%', () => {
  assert.ok(ist({ uso: 'commerciale', percentuale: 100 }).avvisi.some(a => /75%/.test(a) && /392\/1978/.test(a)));
  assert.equal(ist({ uso: 'commerciale', percentuale: 100 }).nuovoAnnuo, 12144);
  assert.deepEqual(ist({ uso: 'abitativo', percentuale: 100 }).avvisi, []);
});

test('ISTAT con cedolare secca non si aggiorna', () => {
  const r = ist({ cedolare: true });
  assert.equal(r.ok, false);
  assert.match(r.errore, /art\. 3, comma 11/);
});

test('ISTAT mese non pubblicato', () => {
  const r = ist({ meseRif: '2026-12' });
  assert.equal(r.ok, false);
  assert.match(r.errore, /dicembre 2026 non disponibile/);
});

test('ISTAT tabella vecchia', () => {
  const r = CLOC.adeguamentoIstat({ canone: 12000, meseRif: '2026-10', percentuale: 75, uso: 'abitativo', cedolare: false }, FOI, '2027-03-01');
  assert.equal(r.ok, true);
  assert.ok(r.avvisi.some(a => /non aggiornata/.test(a)));
});

test('ISTAT canone non valido', () => {
  assert.equal(ist({ canone: 0 }).ok, false);
});

// ---------------------------------------------------------------- imposta di registro
const tasso = y => (y >= 2027 ? 3.4 : y === 2026 ? 1.6 : undefined);
const OPZ = { tassoLegale: tasso, lavorativo: SDZ.lavorativo };
const reg = (x = {}, o = OPZ) => CLOC.registroLocazione({ atto: 'registrazione', tipo: 'abitativo', canoni: [12000], durata: 4, inizio: '2027-02-01', modo: 'annuale', cedolare: false, ivaImponibile: false, ...x }, o);
const sintesi = r => r.versamenti.map(v => [v.scadenza, v.imposta, v.codice, v.calcolato]);

test('registro annuale', () => {
  const r = reg();
  assert.equal(r.ok, true);
  assert.deepEqual(sintesi(r), [
    ['2027-03-03', 240, '1500', true],
    ['2028-03-02', 240, '1501', true],
    ['2029-03-05', 240, '1501', true], // 3/3/2029 è sabato
    ['2030-03-04', 240, '1501', true], // 3/3/2030 è domenica
  ]);
  assert.equal(r.versamenti[0].aliquota, 2);
});

test('registro: la prima registrazione decorre dalla stipula', () => {
  assert.equal(reg({ stipula: '2027-01-20' }).versamenti[0].scadenza, '2027-02-19');
});

test('registro minimo 67 euro su ogni versamento', () => {
  assert.deepEqual(reg({ canoni: [3000] }).versamenti.map(v => v.imposta), [67, 67, 67, 67]);
});

test('registro intera durata con riduzione', () => {
  const r = reg({ modo: 'intera' });
  assert.equal(r.versamenti.length, 1);
  const v = r.versamenti[0];
  assert.equal(v.base, 48000);
  assert.equal(v.riduzione, 6.8);
  assert.equal(v.imposta, 895); // 960 - 65,28 = 894,72
  assert.equal(v.codice, '1500');
});

test('registro canone a scaletta', () => {
  const r = reg({ modo: 'intera', canoni: [10000, 11000, 12000, 12000] });
  assert.equal(r.versamenti[0].imposta, 839); // 900 - 61,20
  assert.deepEqual(reg({ canoni: [10000, 11000, 12000, 12000] }).versamenti.map(v => v.imposta), [200, 220, 240, 240]);
});

test('registro scaletta con canoni mancanti', () => {
  const r = reg({ canoni: [10000, 11000, 12000] });
  assert.equal(r.ok, false);
  assert.match(r.errore, /servono 4 canoni/);
});

test('registro strumentale 1% anche se imponibile IVA', () => {
  assert.equal(reg({ tipo: 'strumentale', canoni: [30000] }).versamenti[0].imposta, 300);
  assert.equal(reg({ tipo: 'strumentale', canoni: [30000], ivaImponibile: true }).versamenti[0].imposta, 300);
});

test('registro abitativo imponibile IVA: misura fissa, non calcolato', () => {
  const r = reg({ ivaImponibile: true });
  assert.equal(r.ok, false);
  assert.match(r.errore, /art\. 44/);
});

test('registro fondo rustico: intera durata senza riduzione', () => {
  assert.equal(reg({ tipo: 'rustico', canoni: [5000], durata: 1 }).versamenti[0].imposta, 67);
  const r = reg({ tipo: 'rustico', canoni: [5000], modo: 'annuale' });
  assert.equal(r.versamenti.length, 1);
  assert.equal(r.versamenti[0].imposta, 100); // 20.000 × 0,5%
  assert.equal(r.versamenti[0].riduzione, 0);
  assert.ok(r.avvisi.some(a => /fondi rustici/.test(a)));
});

test('registro con cedolare secca non dovuto', () => {
  const r = reg({ cedolare: true });
  assert.equal(r.ok, false);
  assert.match(r.errore, /art\. 3, comma 2/);
});

test('registro: versamenti prima del 2027 non calcolati', () => {
  const r = reg({ inizio: '2026-03-01' });
  assert.equal(r.ok, true);
  assert.deepEqual(sintesi(r), [
    ['2026-03-31', null, '1500', false],
    ['2027-03-31', 240, '1501', true],
    ['2028-03-31', 240, '1501', true],
    ['2029-04-03', 240, '1501', true], // 31/3 sabato, 2/4 Pasquetta
  ]);
  assert.match(r.versamenti[0].nota, /DPR 131\/1986/);
});

test('registro proroga', () => {
  const a = reg({ atto: 'proroga', durata: 2, inizio: '2031-02-01' });
  assert.deepEqual(sintesi(a), [['2031-03-03', 240, '1504', true], ['2032-03-02', 240, '1501', true]]);
  const b = reg({ atto: 'proroga', durata: 2, inizio: '2031-02-01', modo: 'intera' });
  assert.equal(b.versamenti[0].imposta, 464); // 480 - 3,4% = 463,68
  assert.equal(b.versamenti[0].codice, '1504');
});

test('registro: tasso legale mancante per l\'intera durata', () => {
  const r = reg({ modo: 'intera', inizio: '2028-02-01' }, { tassoLegale: y => (y === 2027 ? 3.4 : undefined), lavorativo: SDZ.lavorativo });
  assert.equal(r.ok, false);
  assert.match(r.errore, /Tasso legale 2028 non disponibile/);
});

test('registro durata 1 anno: un solo versamento', () => {
  const r = reg({ durata: 1, modo: 'intera' });
  assert.equal(r.versamenti.length, 1);
  assert.equal(r.versamenti[0].imposta, 240); // contratto non pluriennale: nessuna riduzione
});
