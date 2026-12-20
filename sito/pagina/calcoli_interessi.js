/* Interessi legali e ravvedimento operoso (funzioni pure, nessun accesso alla pagina).
   Prove: node --test scripts/test_calcoli_interessi.mjs
   - Interessi legali: art. 1284 c.c., interesse semplice, anno di 365 giorni, tasso dell'anno (decreti MEF).
   - Ravvedimento per omesso o tardivo versamento:
     violazioni dal 1/9/2024 (D.Lgs. 87/2024, art. 5): sanzione 25%, metà entro 90 giorni, 1/15 al giorno entro 15
     (D.Lgs. 173/2024 art. 38, già D.Lgs. 471/1997 art. 13); riduzioni 1/10 entro 30 giorni, 1/9 entro 90, 1/8 entro
     il termine della dichiarazione dell'anno o un anno, 1/7 oltre (D.Lgs. 173/2024 art. 14, già D.Lgs. 472/1997 art. 13).
     Violazioni prima del 1/9/2024: 30%, 15% entro 90 giorni, 1% al giorno entro 14; riduzioni 1/10, 1/9, 1/8 entro un anno,
     1/7 entro due anni, 1/6 oltre (scheda «Ravvedimento» dell'Agenzia delle Entrate).
     Interessi al tasso legale giorno per giorno (D.Lgs. 173/2024 art. 14, c. 4).
     Il testo unico D.Lgs. 173/2024 si applica dal 1/1/2027 (art. 102). */
const CINT = (() => {
  const INIZIO_TU = '2027-01-01';
  const NUOVE_REGOLE = '2024-09-01';
  const cent = x => Math.round(x * 100) / 100;
  const dataOk = s => /^\d{4}-\d{2}-\d{2}$/.test(s || '') && !isNaN(Date.parse(s + 'T00:00:00Z'));
  const ms = s => Date.parse(s + 'T00:00:00Z');
  const GIORNO = 864e5;

  /* giorni per anno tra due date: dal giorno dopo «da» fino ad «a» compreso */
  function giorniPerAnno(da, a) {
    const A = ms(da), B = ms(a), out = [];
    for (let y = new Date(A).getUTCFullYear(); y <= new Date(B).getUTCFullYear(); y++) {
      const s = Math.max(A, Date.UTC(y - 1, 11, 31)), e = Math.min(B, Date.UTC(y, 11, 31));
      const g = Math.round((e - s) / GIORNO);
      if (g > 0) out.push({ anno: y, giorni: g });
    }
    return out;
  }

  /* interessi semplici per anno; null se manca il tasso di un anno */
  function quote(capitale, da, a, tassoAnno, tassoFisso) {
    const righe = [];
    for (const { anno, giorni } of giorniPerAnno(da, a)) {
      const t = typeof tassoFisso === 'number' && isFinite(tassoFisso) ? tassoFisso : tassoAnno(anno);
      if (typeof t !== 'number') return { errore: `Tasso legale ${anno} non disponibile: il calcolo non si può fare.` };
      righe.push({ anno, giorni, tasso: t, esatto: capitale * t * giorni / 36500 });
    }
    const totale = cent(righe.reduce((s, r) => s + r.esatto, 0));
    return { righe: righe.map(({ esatto, ...r }) => ({ ...r, interessi: cent(esatto) })), totale };
  }

  function interessiLegali(d, tassoAnno) {
    const no = errore => ({ ok: false, errore });
    if (!(d.capitale > 0)) return no('Indicare il capitale.');
    if (!dataOk(d.da) || !dataOk(d.a)) return no('Indicare le due date.');
    if (ms(d.a) <= ms(d.da)) return no('La data finale deve essere successiva a quella iniziale.');
    if (d.tassoFisso != null && !(d.tassoFisso >= 0)) return no('Il tasso fisso non è valido.');
    const q = quote(d.capitale, d.da, d.a, tassoAnno, d.tassoFisso);
    if (q.errore) return no(q.errore);
    return { ok: true, righe: q.righe, totale: q.totale, montante: cent(d.capitale + q.totale), giorni: q.righe.reduce((s, r) => s + r.giorni, 0) };
  }

  /* percentuale della sanzione ridotta, con la frazione e la sanzione di base */
  function riduzione(g, nuovo, entroDichiarazione) {
    if (nuovo) {
      const base = g <= 14 ? 12.5 * g / 15 : g <= 90 ? 12.5 : 25;
      const frazione = g <= 30 ? '1/10' : g <= 90 ? '1/9' : (entroDichiarazione ?? g <= 365) ? '1/8' : '1/7';
      return { base, frazione };
    }
    const base = g <= 14 ? g : g <= 90 ? 15 : 30;
    const frazione = g <= 30 ? '1/10' : g <= 90 ? '1/9' : g <= 365 ? '1/8' : g <= 730 ? '1/7' : '1/6';
    return { base, frazione };
  }

  function ravvedimento(d, tassoAnno) {
    const no = errore => ({ ok: false, errore, avvisi: [] });
    if (!(d.imposta > 0)) return no('Indicare l\'imposta non versata.');
    if (!dataOk(d.scadenza) || !dataOk(d.versamento)) return no('Indicare la scadenza e la data del versamento.');
    if (ms(d.versamento) <= ms(d.scadenza)) return no('La data del versamento deve essere successiva alla scadenza.');
    const termine = dataOk(d.termineDichiarazione) ? d.termineDichiarazione : '';
    const g = Math.round((ms(d.versamento) - ms(d.scadenza)) / GIORNO);
    const nuovo = d.scadenza >= NUOVE_REGOLE;
    const { base, frazione } = riduzione(g, nuovo, termine ? d.versamento <= termine : undefined);
    const perc = base / Number(frazione.slice(2));
    const q = quote(d.imposta, d.scadenza, d.versamento, tassoAnno);
    if (q.errore) return no(q.errore);
    const sanzione = cent(d.imposta * perc / 100);
    const disciplina = !nuovo ? 'previgente' : d.versamento >= INIZIO_TU ? 'tu' : 'vigente';
    const avvisi = [];
    if (!nuovo && d.versamento >= INIZIO_TU) avvisi.push('Violazione commessa prima del 1° settembre 2024: si applicano le regole precedenti (D.Lgs. 87/2024, art. 5). Dal 2027 il testo unico delle sanzioni (D.Lgs. 173/2024) abroga l\'art. 13 del D.Lgs. 472/1997: verificare la disciplina applicabile al caso.');
    if (!nuovo && termine) avvisi.push('Per le violazioni prima del 1° settembre 2024 lo strumento usa le soglie di uno e due anni: il termine della dichiarazione non è considerato.');
    if (nuovo && g > 90 && !termine) avvisi.push('Riduzione a 1/8 o 1/7 calcolata con la soglia di un anno: se la violazione è legata a una dichiarazione periodica, indicare il termine di presentazione della dichiarazione relativa all\'anno della violazione.');
    return { ok: true, giorni: g, nuovo, frazione, base, perc, sanzione, interessi: q.totale, righe: q.righe,
      totale: cent(d.imposta + sanzione + q.totale), disciplina, termine, avvisi };
  }

  return { INIZIO_TU, NUOVE_REGOLE, giorniPerAnno, interessiLegali, ravvedimento };
})();
if (typeof module !== 'undefined') module.exports = CINT;
