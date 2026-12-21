// Prove della logica dei materiali NotebookLM: node --test scripts/test_nb_materiali.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const NBM = require('../sito/pagina/nb_materiali.js');

test('nove materiali, nell\'ordine', () => {
  assert.equal(NBM.MATERIALI.length, 9);
  assert.deepEqual(NBM.MATERIALI.map(m => m.k), ['report', 'slide', 'mappa', 'audio', 'video', 'info', 'tabella', 'flash', 'quiz']);
  assert.deepEqual(NBM.MATERIALI.map(m => m.tool), ['generate_report', 'generate_slide_deck', 'generate_mind_map', 'generate_audio_overview', 'generate_video_overview', 'generate_infographic', 'generate_data_table', 'generate_flashcards', 'generate_quiz']);
  assert.ok(NBM.MATERIALI.every(m => m.nome));
});

test('titoli dei taccuini del mese', () => {
  assert.equal(NBM.titoloTaccuino('quesiti', new Date(2026, 11, 21)), 'Quesiti – dicembre 2026');
  assert.equal(NBM.titoloTaccuino('articoli', new Date(2027, 0, 3)), 'Articoli – gennaio 2027');
});

test('testo della fonte: domanda, risposta e atti', () => {
  const r = NBM.testoFonte({ titolo: 'T', domanda: 'D?', risposta: 'R.', fonti: [{ titolo: 'Circ', url: 'https://a' }] });
  assert.equal(r.troncato, false);
  for (const s of ['DOMANDA: D?', 'RISPOSTA:', '- Circ — https://a']) assert.ok(r.testo.includes(s), s);
});

test('testo della fonte: oltre 100.000 caratteri viene troncato con la nota', () => {
  const r = NBM.testoFonte({ titolo: 'T', domanda: 'D?', risposta: 'x'.repeat(150000) });
  assert.ok(r.testo.length <= 100000);
  assert.equal(r.troncato, true);
  assert.ok(r.testo.endsWith('[testo troncato]'));
});

test('testo della fonte: articolo con testo', () => {
  const r = NBM.testoFonte({ titolo: 'Art', testo: 'Corpo.' });
  assert.ok(r.testo.includes('Art') && r.testo.includes('Corpo.'));
});

test('chiave di idempotenza stabile e valida', () => {
  assert.equal(NBM.chiave('abc', 'report'), NBM.chiave('abc', 'report'));
  assert.notEqual(NBM.chiave('abc', 'report'), NBM.chiave('abc', 'slide'));
  assert.notEqual(NBM.chiave('abc', 'report'), NBM.chiave('abd', 'report'));
  assert.match(NBM.chiave('abc', 'report'), /^[!-~]{16,128}$/);
  assert.match(NBM.chiave('x'.repeat(5000), 'tabella'), /^[!-~]{16,128}$/);
});

test('argomenti dei nove tool', () => {
  const c = { conn: 'c'.repeat(20), user: '1', notebook: 'n', source: 's', base: 'b' };
  for (const m of NBM.MATERIALI) {
    const { tool, input } = NBM.argomenti(m.k, c);
    assert.equal(tool, m.tool);
    assert.equal(input.language, 'it');
    assert.deepEqual(input.source_ids, ['s']);
    assert.equal(input.notebook_id, 'n');
    assert.equal(input.auth_user_id, '1');
    assert.equal(input.extension_connection, c.conn);
    assert.equal(input.idempotency_key, NBM.chiave('b', m.k));
    assert.ok(String(input.prompt || '').trim(), 'prompt per ' + m.k);
  }
  const a = k => NBM.argomenti(k, c).input;
  assert.equal(a('report').format, 'notebooks_artifact_type_briefing_doc');
  assert.equal(a('slide').format, 'detailed_deck'); assert.equal(a('slide').length, 'default');
  assert.equal(a('audio').format, 'deep_dive'); assert.equal(a('audio').length, 'default');
  assert.equal(a('video').format, 'explainer'); assert.equal(a('video').visual_style, 'auto_select');
  assert.equal(a('info').orientation, 'portrait'); assert.equal(a('info').visual_style, 'professional'); assert.equal(a('info').detail_level, 'standard');
  for (const k of ['flash', 'quiz']) { assert.equal(a(k).count, 'standard'); assert.equal(a(k).difficulty, 'medium'); }
  assert.throws(() => NBM.argomenti('boh', c));
});

test('identificativo dell\'articolo: anche i nomi lunghi restano interi', () => {
  const lungo = 'studio:' + 'fisco--' + 'a'.repeat(170);
  assert.equal(NBM.idArticolo(lungo), lungo);
  assert.equal(NBM.idArticolo(' studio:fisco--iva '), 'studio:fisco--iva');
  assert.equal(NBM.idArticolo('rivista:2026-12-21:2'), 'rivista:2026-12-21:2');
  for (const x of ['', null, 'studio:', 'studio:A B', 'rivista:2026-12-21:0', 'altro:x', 'studio:' + 'a'.repeat(400)])
    assert.equal(NBM.idArticolo(x), '', String(x));
});

test('lettura dell\'articolo: titolo e testo, oppure errore', () => {
  const ok = NBM.letturaArticolo('TITOLO: Avviso di accertamento\n\nCorpo.');
  assert.equal(ok.titolo, 'Avviso di accertamento');
  assert.ok(ok.testo.includes('Corpo.'));
  assert.equal(ok.errore, undefined);
  for (const t of ['', '  ', 'Articolo non trovato: studio:x', 'Identificativo non valido: «x».', 'Errore della banca dati: boh. Riprova tra poco.'])
    assert.ok(NBM.letturaArticolo(t).errore, JSON.stringify(t));
  assert.equal(NBM.letturaArticolo('Articolo non trovato: studio:x').titolo, undefined);
});

test('esito degli errori', () => {
  assert.equal(NBM.esito({ message: 'extension_disconnected' }).stato, 'scollegata');
  assert.equal(NBM.esito({ message: 'Daily quota exceeded' }).stato, 'limite');
  assert.equal(NBM.esito({ code: 'rate_limited' }).stato, 'limite');
  assert.equal(NBM.esito({ message: 'usage limit reached' }).stato, 'limite');
  const e = NBM.esito(new Error('qualcosa'));
  assert.equal(e.stato, 'errore');
  for (const x of [{ message: 'extension_disconnected' }, { message: 'quota' }, new Error('qualcosa'), 'testo', null])
    assert.ok(/[a-zà-ù]/i.test(NBM.esito(x).msg));
});
