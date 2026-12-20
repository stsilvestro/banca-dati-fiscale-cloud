/* IVA, scorporo e ritenuta d'acconto (funzioni pure, nessun accesso alla pagina).
   Prove: node --test scripts/test_calcoli_iva.mjs
   - IVA: D.P.R. 633/1972, art. 16 (aliquota 22%; 4, 5 e 10% per i beni e servizi delle tabelle A).
     Dal 1/1/2027 la disciplina è nel testo unico IVA, D.Lgs. 19 gennaio 2026, n. 10.
   - Scorporo: imponibile = totale / (1 + aliquota), arrotondato al centesimo; l'IVA è la differenza.
   - Rivalsa INPS 4% (L. 662/1996, art. 1, c. 212): concorre alla base IVA (art. 13 D.P.R. 633/1972) e alla base
     della ritenuta (messaggio INPS 7751/2012).
   - Ritenuta: D.P.R. 600/1973, art. 25 (lavoro autonomo, 20%; AdE, risposta a interpello 312/2021);
     art. 25-bis (provvigioni: aliquota del primo scaglione IRPEF, 23% ai sensi dell'art. 11 TUIR,
     su 50% dell'importo, o 20% se l'agente si avvale di dipendenti o terzi). */
const CIVA = (() => {
  const cent = x => Math.round((x + Number.EPSILON) * 100) / 100;
  const num = x => typeof x === 'number' && isFinite(x);
  const err = errore => ({ ok: false, errore });
  const aliquotaOk = a => num(a) && a >= 0 && a <= 100;

  const TIPI = {
    autonomo: { nome: 'Compenso di lavoro autonomo', aliquota: 20, quota: 100, norma: 'art. 25 D.P.R. 600/1973' },
    provv50: { nome: 'Provvigioni di agenti e rappresentanti', aliquota: 23, quota: 50, norma: 'art. 25-bis D.P.R. 600/1973' },
    provv20: { nome: 'Provvigioni di agenti con dipendenti o terzi', aliquota: 23, quota: 20, norma: 'art. 25-bis D.P.R. 600/1973' }
  };

  function iva({ imponibile, aliquota }) {
    if (!num(imponibile) || imponibile < 0) return err('Inserisci l\'imponibile.');
    if (!aliquotaOk(aliquota)) return err('L\'aliquota deve essere tra 0 e 100.');
    const i = cent(imponibile * aliquota / 100);
    return { ok: true, imponibile: cent(imponibile), aliquota, iva: i, totale: cent(imponibile + i) };
  }

  function scorporo({ totale, aliquota }) {
    if (!num(totale) || !(totale > 0)) return err('Inserisci il totale comprensivo di IVA.');
    if (!aliquotaOk(aliquota)) return err('L\'aliquota deve essere tra 0 e 100.');
    const imp = cent(totale / (1 + aliquota / 100));
    return { ok: true, totale: cent(totale), aliquota, imponibile: imp, iva: cent(totale - imp) };
  }

  /* fattura del professionista o dell'agente con rivalsa INPS, IVA e ritenuta */
  function fattura({ compenso, rivalsa, aliquotaIva, tipo }) {
    const t = TIPI[tipo];
    if (!t) return err('Tipo di compenso non previsto.');
    if (!num(compenso) || !(compenso > 0)) return err('Inserisci il compenso.');
    if (rivalsa !== 0 && rivalsa !== 4) return err('La rivalsa INPS è del 4% oppure assente.');
    if (!aliquotaOk(aliquotaIva)) return err('L\'aliquota IVA deve essere tra 0 e 100.');
    const riv = cent(compenso * rivalsa / 100), imp = cent(compenso + riv);
    const i = cent(imp * aliquotaIva / 100), totale = cent(imp + i);
    const base = cent(imp * t.quota / 100), rit = cent(base * t.aliquota / 100);
    return { ok: true, tipo, compenso: cent(compenso), rivalsa: riv, imponibile: imp, aliquotaIva, iva: i, totale,
      quotaRitenuta: t.quota, aliquotaRitenuta: t.aliquota, baseRitenuta: base, ritenuta: rit, netto: cent(totale - rit),
      norma: t.norma, nome: t.nome };
  }

  return { TIPI, iva, scorporo, fattura };
})();
if (typeof module !== 'undefined') module.exports = CIVA;
