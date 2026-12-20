// Prove dei controlli formali (partita IVA, codice fiscale, IBAN) e della lettura della fattura elettronica:
// node --test scripts/test_calcoli_verifiche.mjs
// IBAN: ISO 13616, verifica modulo 97 (esempi pubblici di IBAN di prova). Partita IVA e codice fiscale: algoritmo
// della cifra di controllo; esempi di prova pubblici (RSSMRA85T10A562S, 12345678903).
// Fattura: struttura del formato FatturaPA (provvedimento AdE 30/4/2018 e specifiche tecniche).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const V = require('../sito/pagina/calcoli_verifiche.js');

test('partita IVA valida: 12345678903, anche con IT e spazi', () => {
  assert.equal(V.piva('12345678903').ok, true);
  assert.equal(V.piva(' it 123.456.789.03 ').ok, true);
  assert.equal(V.piva('12345678903').matricola, '1234567');
  assert.equal(V.piva('12345678903').ufficio, '890');
});

test('partita IVA: cifra di controllo errata e cifra attesa', () => {
  const r = V.piva('12345678901');
  assert.equal(r.ok, false);
  assert.equal(r.atteso, 3);
});

test('partita IVA: lunghezza e caratteri non validi; vuoto', () => {
  assert.equal(V.piva('1234567890').ok, false);
  assert.equal(V.piva('1234567890A').ok, false);
  assert.equal(V.piva('').vuoto, true);
});

test('codice fiscale valido: RSSMRA85T10A562S', () => {
  const r = V.cf('rssmra85t10a562s');
  assert.equal(r.ok, true);
  assert.equal(r.tipo, 'persona');
  assert.equal(r.sesso, 'M');
  assert.equal(r.giorno, 10);
  assert.equal(r.mese, 12);
  assert.equal(r.anno, '85');
  assert.equal(r.catastale, 'A562');
  assert.equal(r.omocodia, false);
});

test('codice fiscale: donna (giorno + 40) e carattere di controllo errato', () => {
  const r = V.cf('RSSMRA85T50A562S');
  assert.equal(r.ok, false);
  assert.match(r.motivo, /controllo/);
  assert.equal(r.atteso.length, 1);
});

test('codice fiscale: formato errato', () => {
  assert.equal(V.cf('RSSMRA85T10A562').ok, false);
  assert.equal(V.cf('1234').ok, false);
});

test('codice fiscale numerico di 11 cifre: stesso controllo della partita IVA', () => {
  const r = V.cf('12345678903');
  assert.equal(r.ok, true);
  assert.equal(r.tipo, 'numerico');
  assert.equal(V.cf('12345678901').ok, false);
});

test('IBAN italiano valido con CIN, ABI, CAB e conto', () => {
  const r = V.iban('IT60 X054 2811 1010 0000 0123 456');
  assert.equal(r.ok, true);
  assert.equal(r.paese, 'IT');
  assert.equal(r.cin, 'X');
  assert.equal(r.cinOk, true);
  assert.equal(r.abi, '05428');
  assert.equal(r.cab, '11101');
  assert.equal(r.conto, '000000123456');
});

test('IBAN esteri validi: DE, GB, FR', () => {
  assert.equal(V.iban('DE89370400440532013000').ok, true);
  assert.equal(V.iban('GB82WEST12345698765432').ok, true);
  assert.equal(V.iban('FR1420041010050500013M02606').ok, true);
});

test('IBAN: cifre di controllo errate, lunghezza errata, Paese sconosciuto, formato', () => {
  assert.match(V.iban('IT61X0542811101000000123456').motivo, /controllo/);
  assert.match(V.iban('IT60X054281110100000012345').motivo, /Lunghezza/);
  assert.match(V.iban('XX60X0542811101000000123456').motivo, /Paese/);
  assert.equal(V.iban('1234').ok, false);
  assert.equal(V.iban('').vuoto, true);
});

/* piccolo lettore XML per le prove (il browser usa DOMParser) */
function leggiXml(xml) {
  const radice = { localName: '#doc', figli: [], attr: {}, testo: '' };
  const pila = [radice];
  for (const m of xml.matchAll(/<(\/?)([\w:.]+)([^>]*?)(\/?)>|([^<]+)/g)) {
    if (m[5] !== undefined) { pila[pila.length - 1].testo += m[5]; continue; }
    if (m[1]) { pila.pop(); continue; }
    const n = { localName: m[2].split(':').pop(), figli: [], attr: {}, testo: '' };
    for (const a of m[3].matchAll(/([\w:]+)="([^"]*)"/g)) n.attr[a[1]] = a[2];
    pila[pila.length - 1].figli.push(n);
    if (!m[4]) pila.push(n);
  }
  const arricchisci = n => {
    n.getAttribute = k => n.attr[k] ?? null;
    n.getElementsByTagNameNS = (_ns, nome) => { const o = []; const v = x => x.figli.forEach(c => { if (c.localName === nome) o.push(c); v(c); }); v(n); return o; };
    Object.defineProperty(n, 'textContent', { get: () => n.testo + n.figli.map(c => c.textContent).join('') });
    n.figli.forEach(arricchisci);
  };
  arricchisci(radice);
  return radice.figli[0];
}

const FATTURA = `<p:FatturaElettronica versione="FPR12" xmlns:p="x">
<FatturaElettronicaHeader>
 <DatiTrasmissione><CodiceDestinatario>ABC1234</CodiceDestinatario></DatiTrasmissione>
 <CedentePrestatore><DatiAnagrafici><IdFiscaleIVA><IdPaese>IT</IdPaese><IdCodice>12345678903</IdCodice></IdFiscaleIVA>
  <Anagrafica><Denominazione>Studio Rossi</Denominazione></Anagrafica><RegimeFiscale>RF19</RegimeFiscale></DatiAnagrafici>
  <Sede><Indirizzo>Via Roma</Indirizzo><NumeroCivico>1</NumeroCivico><CAP>00100</CAP><Comune>Roma</Comune><Provincia>RM</Provincia><Nazione>IT</Nazione></Sede></CedentePrestatore>
 <CessionarioCommittente><DatiAnagrafici><CodiceFiscale>RSSMRA85T10A562S</CodiceFiscale>
  <Anagrafica><Nome>Mario</Nome><Cognome>Rossi</Cognome></Anagrafica></DatiAnagrafici></CessionarioCommittente>
</FatturaElettronicaHeader>
<FatturaElettronicaBody>
 <DatiGenerali><DatiGeneraliDocumento><TipoDocumento>TD01</TipoDocumento><Divisa>EUR</Divisa><Data>2026-12-01</Data><Numero>7</Numero>
  <ImportoTotaleDocumento>122.00</ImportoTotaleDocumento><Causale>Consulenza</Causale>
  <DatiRitenuta><TipoRitenuta>RT01</TipoRitenuta><ImportoRitenuta>20.00</ImportoRitenuta><AliquotaRitenuta>20.00</AliquotaRitenuta><CausalePagamento>A</CausalePagamento></DatiRitenuta>
 </DatiGeneraliDocumento></DatiGenerali>
 <DatiBeniServizi>
  <DettaglioLinee><NumeroLinea>1</NumeroLinea><Descrizione>Consulenza</Descrizione><PrezzoUnitario>100.00</PrezzoUnitario><PrezzoTotale>100.00</PrezzoTotale><AliquotaIVA>22.00</AliquotaIVA></DettaglioLinee>
  <DatiRiepilogo><AliquotaIVA>22.00</AliquotaIVA><ImponibileImporto>100.00</ImponibileImporto><Imposta>22.00</Imposta><EsigibilitaIVA>I</EsigibilitaIVA></DatiRiepilogo>
 </DatiBeniServizi>
 <DatiPagamento><DettaglioPagamento><ModalitaPagamento>MP05</ModalitaPagamento><ImportoPagamento>102.00</ImportoPagamento><IBAN>IT60X0542811101000000123456</IBAN></DettaglioPagamento></DatiPagamento>
</FatturaElettronicaBody></p:FatturaElettronica>`;

test('fattura elettronica: soggetti, documento, righe, riepilogo, pagamento', () => {
  const f = V.fattura(leggiXml(FATTURA));
  assert.equal(f.formato, 'FPR12');
  assert.equal(f.trasmissione.codiceDestinatario, 'ABC1234');
  assert.equal(f.cedente.nome, 'Studio Rossi');
  assert.equal(f.cedente.piva, 'IT12345678903');
  assert.equal(f.cedente.regime, 'RF19');
  assert.equal(f.cedente.indirizzo, 'Via Roma 1, 00100 Roma (RM)');
  assert.equal(f.cessionario.nome, 'Mario Rossi');
  assert.equal(f.cessionario.cf, 'RSSMRA85T10A562S');
  const d = f.documenti[0];
  assert.equal(d.tipo, 'TD01');
  assert.equal(d.numero, '7');
  assert.equal(d.data, '2026-12-01');
  assert.equal(d.totale, '122.00');
  assert.deepEqual(d.causali, ['Consulenza']);
  assert.equal(d.ritenute[0].aliquota, '20.00');
  assert.equal(d.righe.length, 1);
  assert.equal(d.righe[0].descrizione, 'Consulenza');
  assert.equal(d.riepiloghi[0].imposta, '22.00');
  assert.equal(d.riepiloghi[0].esigibilita, 'I');
  assert.equal(d.pagamenti[0].iban, 'IT60X0542811101000000123456');
});

test('fattura elettronica: un file che non è una fattura dà null', () => {
  assert.equal(V.fattura(leggiXml('<Altro><x>1</x></Altro>')), null);
});
