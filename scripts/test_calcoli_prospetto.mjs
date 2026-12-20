// Prove del prospetto comune dei Calcoli dello studio: node --test scripts/test_calcoli_prospetto.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const CDP = require('../sito/pagina/calcoli_prospetto.js');

const NOTA = 'Calcolo indicativo, da verificare dal professionista sul caso concreto.';
const base = () => ({
  studio: 'Studio Prova\nVia Uno 1',
  cliente: 'Contratto via Due',
  titolo: 'Adeguamento ISTAT del canone',
  data: '2026-12-20',
  esito: { risultato: 'Nuovo canone annuo: 12.108,00 €', cosaFare: ['Comunicare il nuovo canone'], spiegazione: 'Il canone sale dello 0,9%.' },
  tecnico: {
    dati: [['Canone annuo', '12.000,00 €']],
    tabelle: [{ nome: 'Indice FOI', fonte: 'ISTAT', aggiornato: '2026-12-15' }],
    passaggi: ['12.000 × 1,009 = 12.108'],
    norme: [{ testo: 'L. 392/1978, art. 32', url: 'https://www.normattiva.it/x' }],
  },
  avvisi: [],
});

test('prospetto completo', () => {
  const h = CDP.prospettoHTML(base());
  const pos = [
    h.indexOf('Studio Prova'),
    h.indexOf('<h1>Adeguamento ISTAT del canone</h1>'),
    h.indexOf('Riferimento: Contratto via Due'),
    h.indexOf('20/12/2026'),
    h.indexOf('<section class="cdp-cliente">'),
    h.indexOf('<section class="cdp-tecnico">'),
    h.indexOf(NOTA),
  ];
  assert.ok(pos.every(p => p >= 0), `manca una parte: ${pos}`);
  assert.deepEqual([...pos].sort((a, b) => a - b), pos, 'ordine sbagliato');
  assert.ok(h.includes('Comunicare il nuovo canone') && h.includes('12.000 × 1,009 = 12.108'));
  assert.ok(h.includes('Indice FOI') && h.includes('15/12/2026'));
});

test('senza intestazione', () => {
  const h = CDP.prospettoHTML({ ...base(), studio: '', cliente: '' });
  assert.ok(!h.includes('cdp-studio'));
  assert.ok(!h.includes('Riferimento:'));
  assert.ok(h.includes('<h1>Adeguamento ISTAT del canone</h1>'));
});

test('testo come testo', () => {
  const h = CDP.prospettoHTML({ ...base(), cliente: 'Rossi & <b>Figli</b>', studio: 'A<i>\nB' });
  assert.ok(h.includes('Rossi &amp; &lt;b&gt;Figli&lt;/b&gt;'));
  assert.ok(!h.includes('<b>Figli'));
  assert.ok(h.includes('A&lt;i&gt;<br>B'));
});

test('avvisi nella pagina del cliente', () => {
  const h = CDP.prospettoHTML({ ...base(), avvisi: ['Variazione negativa'] });
  const i = h.indexOf('Variazione negativa');
  assert.ok(i > h.indexOf('cdp-cliente') && i < h.indexOf('cdp-tecnico'));
});

test('link norme', () => {
  const p = base();
  p.tecnico.norme.push({ testo: 'Norma senza link', url: 'javascript:alert(1)' });
  const h = CDP.prospettoHTML(p);
  assert.ok(h.includes('<a href="https://www.normattiva.it/x">L. 392/1978, art. 32</a>'));
  assert.ok(!h.includes('javascript:'));
  assert.ok(h.includes('Norma senza link'));
});
