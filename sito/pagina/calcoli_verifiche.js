/* Controlli formali (partita IVA, codice fiscale, IBAN) e lettura della fattura elettronica (funzioni pure).
   Prove: node --test scripts/test_calcoli_verifiche.mjs
   - Partita IVA e codice fiscale: si controlla solo la forma e la cifra (o il carattere) di controllo; non si dice
     se il numero è attivo o se corrisponde a una persona (servizi dell'Agenzia delle Entrate, VIES).
   - IBAN: lunghezza per Paese e cifre di controllo con modulo 97 (ISO 13616, area SEPA); per Italia e San Marino
     anche il CIN, calcolato come il carattere di controllo del codice fiscale.
   - Fattura elettronica: struttura del formato FatturaPA (provvedimento dell'Agenzia delle Entrate del 30 aprile 2018
     e specifiche tecniche); il file XML trasmesso con il Sistema di Interscambio resta il documento valido. */
const CVER = (() => {
  const vuoto = { ok: false, vuoto: true };
  const no = motivo => ({ ok: false, motivo });

  function piva(s, comeCf) {
    s = String(s ?? '').replace(/[\s.\-]/g, '').toUpperCase().replace(/^IT/, '');
    if (!s) return vuoto;
    if (!/^\d{11}$/.test(s)) return no('La partita IVA italiana è formata da 11 cifre (eventualmente precedute da IT).');
    let t = 0;
    for (let i = 0; i < 10; i++) { let d = +s[i]; if (i % 2) { d *= 2; if (d > 9) d -= 9; } t += d; }
    const atteso = (10 - t % 10) % 10;
    if (atteso !== +s[10]) return { ok: false, motivo: `Cifra di controllo errata: con queste prime 10 cifre l'ultima dovrebbe essere ${atteso}.`, atteso };
    return { ok: true, numero: s, matricola: s.slice(0, 7), ufficio: s.slice(7, 10), controllo: s[10] };
  }

  const DISPARI = { 0: 1, 1: 0, 2: 5, 3: 7, 4: 9, 5: 13, 6: 15, 7: 17, 8: 19, 9: 21, A: 1, B: 0, C: 5, D: 7, E: 9, F: 13, G: 15, H: 17, I: 19, J: 21, K: 2, L: 4, M: 18, N: 20, O: 11, P: 3, Q: 6, R: 8, S: 12, T: 14, U: 16, V: 10, W: 22, X: 25, Y: 24, Z: 23 };
  const pari = c => /\d/.test(c) ? +c : c.charCodeAt(0) - 65;
  const controllo = s => { let t = 0; for (let i = 0; i < s.length; i++) t += i % 2 ? pari(s[i]) : DISPARI[s[i]]; return String.fromCharCode(65 + t % 26); };

  function cf(s) {
    s = String(s ?? '').replace(/\s/g, '').toUpperCase();
    if (!s) return vuoto;
    if (/^\d{11}$/.test(s)) { const r = piva(s); return r.ok ? { ...r, tipo: 'numerico' } : { ...r, tipo: 'numerico' }; }
    if (!/^[A-Z]{6}[0-9LMNPQRSTUV]{2}[ABCDEHLMPRST][0-9LMNPQRSTUV]{2}[A-Z][0-9LMNPQRSTUV]{3}[A-Z]$/.test(s))
      return no('Il codice fiscale delle persone fisiche ha 16 caratteri: 6 lettere, 2 cifre, 1 lettera, 2 cifre, 1 lettera, 3 cifre, 1 lettera (le cifre possono essere sostituite da lettere in caso di omocodia).');
    const atteso = controllo(s.slice(0, 15));
    if (atteso !== s[15]) return { ok: false, motivo: `Carattere di controllo errato: dovrebbe essere ${atteso}.`, atteso };
    const cifre = x => x.replace(/[LMNPQRSTUV]/g, c => 'LMNPQRSTUV'.indexOf(c));
    const gg = +cifre(s.slice(9, 11)), donna = gg > 40;
    return { ok: true, tipo: 'persona', sesso: donna ? 'F' : 'M', giorno: donna ? gg - 40 : gg, mese: 'ABCDEHLMPRST'.indexOf(s[8]) + 1,
      anno: cifre(s.slice(6, 8)), catastale: s[11] + cifre(s.slice(12, 15)), omocodia: /[LMNPQRSTUV]/.test(s.slice(6, 8) + s.slice(9, 11) + s.slice(12, 15)) };
  }

  const LUNGHEZZE = { AD: 24, AT: 20, BE: 16, BG: 22, CH: 21, CY: 28, CZ: 24, DE: 22, DK: 18, EE: 20, ES: 24, FI: 18, FR: 27, GB: 22, GI: 23, GR: 27, HR: 21, HU: 28, IE: 22, IS: 26, IT: 27, LI: 21, LT: 20, LU: 20, LV: 21, MC: 27, MT: 31, NL: 18, NO: 15, PL: 28, PT: 25, RO: 24, SE: 24, SI: 19, SK: 24, SM: 27, VA: 22 };
  const mod97 = s => { const r = (s.slice(4) + s.slice(0, 4)).replace(/[A-Z]/g, c => c.charCodeAt(0) - 55); let m = 0; for (let i = 0; i < r.length; i += 7) m = +(String(m) + r.slice(i, i + 7)) % 97; return m; };

  function iban(s) {
    s = String(s ?? '').replace(/[\s-]/g, '').toUpperCase();
    if (!s) return vuoto;
    if (!/^[A-Z]{2}\d{2}[A-Z0-9]+$/.test(s)) return no('L\'IBAN inizia con 2 lettere del Paese e 2 cifre di controllo, seguite da lettere e cifre.');
    const paese = s.slice(0, 2), lunghezza = LUNGHEZZE[paese];
    if (!lunghezza) return no(`Paese ${paese} non compreso nell'elenco SEPA usato da questo controllo.`);
    if (s.length !== lunghezza) return no(`Lunghezza errata: un IBAN ${paese} ha ${lunghezza} caratteri, questo ne ha ${s.length}.`);
    if (mod97(s) !== 1) return no('Cifre di controllo errate (verifica modulo 97 non superata): probabile errore di battitura.');
    const r = { ok: true, paese, lunghezza, iban: s };
    if (paese === 'IT' || paese === 'SM') {
      r.cin = s[4]; r.abi = s.slice(5, 10); r.cab = s.slice(10, 15); r.conto = s.slice(15);
      r.cinAtteso = controllo(r.abi + r.cab + r.conto); r.cinOk = r.cin === r.cinAtteso;
    }
    return r;
  }

  /* lettura di una fattura FatturaPA da un elemento radice (DOM del browser o equivalente) */
  function fattura(R) {
    if (!R || !/FatturaElettronica/i.test(R.localName || '')) return null;
    const tutti = (n, el = R) => [...el.getElementsByTagNameNS('*', n)];
    const q = (el, ...p) => { let x = el; for (const n of p) { x = x && tutti(n, x)[0]; if (!x) return ''; } return x.textContent.trim(); };
    const sogg = el => {
      if (!el) return null;
      const a = tutti('Anagrafica', el)[0], sede = tutti('Sede', el)[0];
      const via = sede ? [q(sede, 'Indirizzo'), q(sede, 'NumeroCivico')].filter(Boolean).join(' ') : '';
      const luogo = sede ? [q(sede, 'CAP'), q(sede, 'Comune'), q(sede, 'Provincia') && `(${q(sede, 'Provincia')})`].filter(Boolean).join(' ') : '';
      const naz = sede && q(sede, 'Nazione') !== 'IT' ? q(sede, 'Nazione') : '';
      return { nome: q(a, 'Denominazione') || [q(a, 'Nome'), q(a, 'Cognome')].filter(Boolean).join(' '),
        piva: q(el, 'IdFiscaleIVA', 'IdPaese') + q(el, 'IdFiscaleIVA', 'IdCodice'), cf: q(el, 'CodiceFiscale'), regime: q(el, 'RegimeFiscale'),
        indirizzo: [via, luogo, naz].filter(Boolean).join(', ') };
    };
    const H = tutti('FatturaElettronicaHeader')[0] || R;
    const documenti = tutti('FatturaElettronicaBody').map(B => {
      const G = tutti('DatiGeneraliDocumento', B)[0];
      return { tipo: q(G, 'TipoDocumento'), numero: q(G, 'Numero'), data: q(G, 'Data'), divisa: q(G, 'Divisa'), totale: q(G, 'ImportoTotaleDocumento'),
        causali: tutti('Causale', G).map(c => c.textContent.trim()),
        ritenute: tutti('DatiRitenuta', G).map(r => ({ tipo: q(r, 'TipoRitenuta'), importo: q(r, 'ImportoRitenuta'), aliquota: q(r, 'AliquotaRitenuta') })),
        casse: tutti('DatiCassaPrevidenziale', G).map(c => ({ tipo: q(c, 'TipoCassa'), aliquota: q(c, 'AlCassa'), importo: q(c, 'ImportoContributoCassa') })),
        bollo: (b => b ? q(b, 'ImportoBollo') : '')(tutti('DatiBollo', G)[0]),
        righe: tutti('DettaglioLinee', B).map(r => ({ descrizione: q(r, 'Descrizione'), codice: q(r, 'CodiceValore'), quantita: q(r, 'Quantita'), unita: q(r, 'UnitaMisura'),
          prezzo: q(r, 'PrezzoUnitario'), totale: q(r, 'PrezzoTotale'), aliquota: q(r, 'AliquotaIVA'), natura: q(r, 'Natura') })),
        riepiloghi: tutti('DatiRiepilogo', B).map(r => ({ aliquota: q(r, 'AliquotaIVA'), natura: q(r, 'Natura'), esigibilita: q(r, 'EsigibilitaIVA'),
          imponibile: q(r, 'ImponibileImporto'), imposta: q(r, 'Imposta'), riferimento: q(r, 'RiferimentoNormativo') })),
        pagamenti: tutti('DettaglioPagamento', B).map(p => ({ modalita: q(p, 'ModalitaPagamento'), scadenza: q(p, 'DataScadenzaPagamento'), importo: q(p, 'ImportoPagamento'), iban: q(p, 'IBAN') })),
        allegati: tutti('Allegati', B).map(a => q(a, 'NomeAttachment')).filter(Boolean) };
    });
    return { formato: R.getAttribute('versione') || q(H, 'FormatoTrasmissione') || '', trasmissione: { codiceDestinatario: q(H, 'CodiceDestinatario'), pec: q(H, 'PECDestinatario') },
      cedente: sogg(tutti('CedentePrestatore', H)[0]), cessionario: sogg(tutti('CessionarioCommittente', H)[0]), terzo: sogg(tutti('TerzoIntermediarioOSoggettoEmittente', H)[0]), documenti };
  }

  return { piva, cf, iban, fattura, controllo, LUNGHEZZE };
})();
if (typeof module !== 'undefined') module.exports = CVER;
