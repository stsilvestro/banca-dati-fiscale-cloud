/* IMU, imposta municipale propria (funzioni pure, nessun accesso alla pagina).
   Prove: node --test scripts/test_calcoli_imu.mjs
   Norme lette sul testo vigente (Normattiva, versione del 27/11/2026): L. 27 dicembre 2019, n. 160, art. 1:
   - c. 740: l'abitazione principale non è presupposto, salvo A/1, A/8, A/9; c. 741: definizioni (pertinenze: una sola
     per ciascuna categoria C/2, C/6, C/7);
   - c. 745: base dei fabbricati = rendita × 1,05 × moltiplicatore (160, 140, 80, 65, 55 secondo la categoria);
   - c. 746: aree fabbricabili al valore venale; terreni = reddito dominicale × 1,25 × 135;
   - c. 747: base ridotta del 50% (fabbricati storici o artistici; inagibili, per il periodo; comodato ai parenti);
   - c. 748-754: aliquote di base e limiti; c. 753: gruppo D, quota dello 0,76% allo Stato;
   - c. 749: detrazione di 200 euro per l'abitazione principale di lusso, in dodicesimi e per quota;
   - c. 758: terreni esenti; c. 760: canone concordato, imposta al 75%;
   - c. 761: imposta per quota e mesi (il mese è computato per intero se il possesso supera la metà dei giorni);
   - c. 762: rate al 16 giugno e al 16 dicembre; la prima rata usa aliquota e detrazione dell'anno precedente.
   Arrotondamento all'euro per ciascun versamento: L. 296/2006, art. 1, c. 166.
   Codici tributo F24: risoluzione dell'Agenzia delle Entrate n. 29/E del 29/5/2020. */
const CIMU = (() => {
  const cent = x => Math.round((x + Number.EPSILON) * 100) / 100;
  const num = x => typeof x === 'number' && isFinite(x);
  const err = errore => ({ ok: false, errore });
  const virg = n => String(n).replace('.', ',');

  /* arrotondamento all'euro: per difetto fino a 49 centesimi, per eccesso da 50 */
  const euro = x => { const c = Math.round(x * 100), e = Math.floor(c / 100); return (c - e * 100) <= 49 ? e : e + 1; };

  /* moltiplicatori del comma 745 */
  const CATEGORIE = {
    A: { nome: 'Gruppo A (escluso A/10)', molt: 160 },
    A10: { nome: 'A/10 (uffici)', molt: 80 },
    B: { nome: 'Gruppo B', molt: 140 },
    C1: { nome: 'C/1 (negozi)', molt: 55 },
    C2: { nome: 'C/2 (magazzini)', molt: 160 },
    C3: { nome: 'C/3 (laboratori)', molt: 140 },
    C4: { nome: 'C/4', molt: 140 },
    C5: { nome: 'C/5', molt: 140 },
    C6: { nome: 'C/6 (autorimesse)', molt: 160 },
    C7: { nome: 'C/7 (tettoie)', molt: 160 },
    D: { nome: 'Gruppo D (escluso D/5)', molt: 65, gruppoD: true },
    D5: { nome: 'D/5 (istituti di credito)', molt: 80, gruppoD: true }
  };

  const USI = {
    ab_lusso: 'Abitazione principale A/1, A/8, A/9 e pertinenze',
    ab_principale: 'Abitazione principale non di lusso (esente)',
    rurale: 'Fabbricato rurale ad uso strumentale',
    fabbricato: 'Altro fabbricato',
    terreno: 'Terreno agricolo',
    area: 'Area fabbricabile'
  };

  const CODICI = {
    '3912': 'Abitazione principale e pertinenze (A/1, A/8, A/9) – Comune',
    '3913': 'Fabbricati rurali ad uso strumentale – Comune',
    '3914': 'Terreni – Comune',
    '3916': 'Aree fabbricabili – Comune',
    '3918': 'Altri fabbricati – Comune',
    '3925': 'Immobili ad uso produttivo gruppo D – Stato',
    '3930': 'Immobili ad uso produttivo gruppo D – incremento Comune'
  };

  const QUOTA_STATO = 0.76;

  function controlla(i, n) {
    const e = t => `Immobile ${n}: ${t}`;
    if (!USI[i.uso]) return e('indica l\'uso.');
    if (!(num(i.quota) && i.quota > 0 && i.quota <= 100)) return e('la quota di possesso deve essere tra 0 e 100.');
    if (!(Number.isInteger(i.mesi) && i.mesi >= 1 && i.mesi <= 12)) return e('i mesi di possesso devono essere da 1 a 12.');
    if (i.esente || i.uso === 'ab_principale') return '';
    if (i.uso === 'terreno') { if (!(num(i.reddito) && i.reddito > 0)) return e('inserisci il reddito dominicale.'); }
    else if (i.uso === 'area') { if (!(num(i.valore) && i.valore > 0)) return e('inserisci il valore venale dell\'area.'); }
    else {
      if (!CATEGORIE[i.cat]) return e('indica la categoria catastale.');
      if (!(num(i.rendita) && i.rendita > 0)) return e('inserisci la rendita catastale.');
    }
    if (!(num(i.aliquota) && i.aliquota >= 0 && i.aliquota <= 2)) return e('inserisci l\'aliquota deliberata dal comune (in %).');
    if (i.aliquotaPrec != null && !(num(i.aliquotaPrec) && i.aliquotaPrec >= 0 && i.aliquotaPrec <= 2)) return e('aliquota dell\'anno prima non valida.');
    if (i.mesiRiduzione != null && !(Number.isInteger(i.mesiRiduzione) && i.mesiRiduzione >= 0 && i.mesiRiduzione <= i.mesi)) return e('i mesi di riduzione non possono superare i mesi di possesso.');
    return '';
  }

  const base = i => {
    if (i.uso === 'terreno') return cent(i.reddito * 1.25 * 135);
    if (i.uso === 'area') return cent(i.valore);
    return cent(i.rendita * 1.05 * CATEGORIE[i.cat].molt);
  };

  /* mesi «equivalenti»: i mesi con riduzione al 50% valgono metà */
  function mesiEq(i) {
    let rid = 0;
    if (i.riduzione === 'storico' || i.riduzione === 'comodato') rid = i.mesi;
    else if (i.riduzione === 'inagibile') rid = i.mesiRiduzione == null ? i.mesi : i.mesiRiduzione;
    return i.mesi - rid + rid * 0.5;
  }

  const codiceDi = i => i.uso === 'ab_lusso' ? '3912' : i.uso === 'rurale' ? '3913' : i.uso === 'terreno' ? '3914'
    : i.uso === 'area' ? '3916' : '3918';

  /* imposta per codice, non arrotondata; usaPrec = aliquote dell'anno prima (per l'acconto) */
  function importi(immobili, usaPrec) {
    const tot = {};
    const add = (c, v) => { tot[c] = (tot[c] || 0) + v; };
    const righe = [];
    let abLusso = 0, detr = 0;
    immobili.forEach(i => {
      if (i.esente || i.uso === 'ab_principale') { righe.push({ base: 0, imposta: 0 }); return; }
      const al = usaPrec && i.aliquotaPrec != null ? i.aliquotaPrec : i.aliquota;
      const b = base(i), bq = b * i.quota / 100, f = mesiEq(i) / 12;
      let imp = bq * al / 100 * f;
      if (i.concordato && i.uso === 'fabbricato') imp *= 0.75;
      const gD = i.uso === 'fabbricato' && CATEGORIE[i.cat].gruppoD;
      if (gD) {
        const stato = bq * Math.min(al, QUOTA_STATO) / 100 * f;
        add('3925', stato); add('3930', imp - stato);
      } else add(codiceDi(i), imp);
      if (i.uso === 'ab_lusso') {
        abLusso += imp;
        if (!i.pertinenza) detr += 200 * i.mesi / 12 * (i.quotaDest == null ? i.quota : i.quotaDest) / 100;
      }
      righe.push({ base: cent(b), imposta: cent(imp) });
    });
    const applicata = Math.min(detr, abLusso);
    if (applicata > 0) add('3912', -applicata);
    return { tot, righe, detrazione: cent(applicata) };
  }

  function avvisi(immobili) {
    const a = [];
    immobili.forEach((i, k) => {
      if (i.esente || i.uso === 'ab_principale' || !num(i.aliquota)) return;
      const n = k + 1;
      if (i.uso === 'ab_lusso' && i.aliquota > 0.6) a.push(`Immobile ${n}: l'aliquota dell'abitazione principale di lusso non può superare lo 0,6% (c. 748: 0,5% più 0,1 punti). Controlla la delibera del comune.`);
      else if (i.uso === 'rurale' && i.aliquota > 0.1) a.push(`Immobile ${n}: per i fabbricati rurali strumentali l'aliquota di base è lo 0,1% e i comuni possono solo ridurla (c. 750). Controlla la delibera del comune.`);
      else if (i.uso === 'fabbricato' && CATEGORIE[i.cat] && CATEGORIE[i.cat].gruppoD) {
        if (i.aliquota < QUOTA_STATO) a.push(`Immobile ${n}: per il gruppo D l'aliquota non può scendere sotto lo 0,76%, riservato allo Stato (c. 753). Controlla la delibera del comune.`);
        else if (i.aliquota > 1.14) a.push(`Immobile ${n}: l'aliquota supera il massimo di legge (1,06% più 0,08 punti, c. 753 e 755). Controlla la delibera del comune.`);
        if (i.cat === 'D5') a.push(`Immobile ${n}: la D/5 è nel gruppo D e qui segue la quota dello Stato; verifica il trattamento sulle istruzioni del Dipartimento delle finanze.`);
      } else if (i.aliquota > 1.14) a.push(`Immobile ${n}: l'aliquota supera il massimo di legge (1,06% più 0,08 punti, c. 754 e 755). Controlla la delibera del comune.`);
    });
    return a;
  }

  function calcola({ anno, immobili }) {
    if (!Number.isInteger(anno) || anno < 2020) return err('Indica l\'anno d\'imposta.');
    if (!Array.isArray(immobili) || !immobili.length) return err('Aggiungi almeno un immobile.');
    for (let k = 0; k < immobili.length; k++) { const m = controlla(immobili[k], k + 1); if (m) return err(m); }
    const a = importi(immobili, false), p = importi(immobili, true);
    const codici = Object.keys(a.tot).sort().map(codice => {
      const annuo = euro(Math.max(0, a.tot[codice])), acconto = euro(Math.max(0, (p.tot[codice] || 0) / 2));
      return { codice, nome: CODICI[codice], annuo, acconto, saldo: annuo - acconto };
    });
    return {
      ok: true, anno, righe: a.righe.map((r, k) => ({ ...r, uso: immobili[k].uso, cat: immobili[k].cat })),
      detrazione: a.detrazione, codici, totale: codici.reduce((s, c) => s + c.annuo, 0),
      totaleAcconto: codici.reduce((s, c) => s + c.acconto, 0), totaleSaldo: codici.reduce((s, c) => s + c.saldo, 0),
      scadenze: { acconto: `${anno}-06-16`, saldo: `${anno}-12-16` }, avvisi: avvisi(immobili)
    };
  }

  return { CATEGORIE, USI, CODICI, euro, calcola, virg };
})();
if (typeof module !== 'undefined') module.exports = CIMU;
