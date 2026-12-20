/* Regime forfetario: simulatore su tre anni e confronto con il regime ordinario (funzioni pure).
   Prove: node --test scripts/test_calcoli_forfetario.mjs
   - L. 190/2014, art. 1: c. 54 (ricavi non oltre 85.000 nell'anno precedente), c. 64 (reddito = ricavi × coefficiente;
     imposta sostitutiva 15%; si deducono i contributi previdenziali versati), c. 65 (5% per l'anno di inizio e i quattro
     successivi), c. 71 (oltre 100.000 il regime cessa dall'anno stesso), c. 77 (contributi artigiani e commercianti
     ridotti del 35%).
   - Valori INPS 2026: circolare n. 14/2026 (artigiani e commercianti) e n. 8/2026 (Gestione separata, 26,07%).
     Usati anche per gli anni successivi finché l'INPS non pubblica i nuovi.
   - Acconti dell'imposta: dovuti oltre 51,65 euro; unico a novembre sotto 257,52; altrimenti due rate del 50%
     (scheda AdE «Imposte sui redditi»; ris. 93/E/2019 per i forfetari).
   - Acconti dei contributi (istruzioni Redditi 2026 PF, fasc. 2, «INPS - Modalità di calcolo degli acconti»):
     due acconti di pari importo; artigiani e commercianti sul reddito eccedente il minimale dell'anno precedente,
     Gestione separata sull'80% del reddito dell'anno precedente.
   - Regime ordinario: TUIR art. 11 (23% fino a 28.000, 33% fino a 50.000, 43% oltre) e art. 13, c. 5 e 5-ter. */
const CFORF = (() => {
  const cent = x => Math.round((x + Number.EPSILON) * 100) / 100;
  const num = x => typeof x === 'number' && isFinite(x);
  const err = errore => ({ ok: false, errore });
  const perc = x => num(x) && x >= 0 && x <= 100;

  const INPS = { anno: 2026, minimale: 18808, fisso: { art: 4521.36, com: 4611.64 }, aliquota: { art: 24, com: 24.48 },
    fascia: 56224, massimale: 122295, massimaleAnte96: 93707, gs: 26.07 };
  const GESTIONI = { gs: 'INPS Gestione separata (professionisti)', art: 'INPS artigiani', com: 'INPS commercianti' };

  /* contributi di competenza dell'anno su un reddito */
  function contributi({ reddito, gestione, gsAliquota = INPS.gs, riduzione = false }) {
    const base = Math.min(Math.max(0, reddito), INPS.massimale);
    if (gestione === 'gs') { const v = cent(base * gsAliquota / 100); return { fisso: 0, variabile: v, totale: v }; }
    const k = riduzione ? 0.65 : 1;
    const fisso = cent(INPS.fisso[gestione] * k);
    const v = cent((Math.max(0, base - INPS.minimale) * INPS.aliquota[gestione] + Math.max(0, base - INPS.fascia)) / 100 * k);
    return { fisso, variabile: v, totale: cent(fisso + v) };
  }

  function accontiImposta(imposta) {
    if (!(imposta > 51.65)) return { tipo: 'nessuno', prima: 0, seconda: 0 };
    if (imposta < 257.52) return { tipo: 'unico', prima: 0, seconda: cent(imposta) };
    const p = cent(imposta / 2);
    return { tipo: 'due', prima: p, seconda: cent(imposta - p) };
  }

  function simula({ anno, ricavi, coef, gestione, gsAliquota = INPS.gs, start = false, riduzione = false }) {
    if (!Number.isInteger(anno) || anno < 2020 || anno > 2040) return err('Indica il primo anno (tra 2020 e 2040).');
    if (!Array.isArray(ricavi) || ricavi.length !== 3 || ricavi.some(r => !num(r) || r < 0)) return err('Inserisci i ricavi dei tre anni (zero se non ce ne sono).');
    if (!perc(coef) || coef === 0) return err('Il coefficiente di redditività deve essere tra 1 e 100.');
    if (!GESTIONI[gestione]) return err('Scegli la gestione previdenziale.');
    if (gestione === 'gs' && !perc(gsAliquota)) return err('L\'aliquota della Gestione separata deve essere tra 0 e 100.');
    const rid = riduzione && gestione !== 'gs', quotaAcc = gestione === 'gs' ? 0.8 : 1;
    const eventi = [], anni = [], avvisi = [];
    const add = (data, cosa, importo, tipo) => { if (Math.abs(importo) > 0.004) eventi.push({ data, cosa, importo: cent(importo), tipo }); };
    let precT = 0, precV = 0, accT = 0, accV = 0;
    const oltre = gestione !== 'gs' ? ' (quota oltre il minimale)' : '';
    for (let i = 0; i < 3; i++) {
      const Y = anno + i, R = ricavi[i], RL = cent(R * coef / 100);
      const c = contributi({ reddito: RL, gestione, gsAliquota, riduzione: rid });
      if (c.fisso) [[`${Y}-05-16`, '1ª'], [`${Y}-08-20`, '2ª'], [`${Y}-11-16`, '3ª'], [`${Y + 1}-02-16`, '4ª']]
        .forEach(([d, n], j) => add(d, `Contributi INPS sul minimale ${Y}, ${n} rata`, j < 3 ? cent(c.fisso / 4) : cent(c.fisso - 3 * cent(c.fisso / 4)), 'c'));
      let accVY = 0;
      if (i) {
        accVY = cent(precV * quotaAcc);
        const a1 = cent(accVY / 2);
        add(`${Y}-06-30`, `Contributi ${Y - 1} a saldo${oltre}`, precV - accV, 'c');
        add(`${Y}-06-30`, `Contributi ${Y}, 1° acconto (50%)`, a1, 'c');
        add(`${Y}-11-30`, `Contributi ${Y}, 2° acconto (50%)`, accVY - a1, 'c');
      }
      const versati = cent(eventi.filter(e => e.tipo === 'c' && e.data.startsWith(String(Y))).reduce((s, e) => s + e.importo, 0));
      const aliquota = start ? 5 : 15, imposta = cent(Math.max(0, RL - versati) * aliquota / 100);
      let accTY = 0;
      if (i) {
        add(`${Y}-06-30`, `Imposta sostitutiva ${Y - 1} a saldo`, precT - accT, 't');
        const a = accontiImposta(precT);
        if (a.tipo !== 'nessuno') { accTY = cent(a.prima + a.seconda);
          if (a.tipo === 'due') add(`${Y}-06-30`, `Imposta sostitutiva ${Y}, 1° acconto (50%)`, a.prima, 't');
          add(`${Y}-11-30`, `Imposta sostitutiva ${Y}, ${a.tipo === 'due' ? '2° acconto (50%)' : 'acconto unico'}`, a.seconda, 't'); }
      }
      anni.push({ anno: Y, ricavi: R, reddito: RL, contributi: c.totale, fisso: c.fisso, variabile: c.variabile, versati, aliquota, imposta,
        accantonare: cent(c.totale + imposta), netto: cent(R - c.totale - imposta) });
      if (R > 100000) avvisi.push(`${Y}: ricavi oltre 100.000 euro, il regime forfetario cessa già dall'anno in corso (art. 1, c. 71, L. 190/2014); il calcolo di quell'anno non è più valido.`);
      else if (R > 85000) avvisi.push(`${Y}: ricavi oltre 85.000 euro, il regime forfetario non si applica dall'anno successivo (art. 1, c. 54 e 71, L. 190/2014).`);
      precT = imposta; precV = c.variabile; accT = accTY; accV = accVY;
    }
    const Y = anno + 3;
    add(`${Y}-06-30`, `Imposta sostitutiva ${Y - 1} a saldo`, precT - accT, 't');
    add(`${Y}-06-30`, `Contributi ${Y - 1} a saldo${oltre}`, precV - accV, 'c');
    eventi.sort((a, b) => a.data.localeCompare(b.data));
    for (const e of eventi) if (e.importo < 0 && /a saldo/.test(e.cosa)) e.cosa = e.cosa.replace('a saldo', 'a credito (da compensare o chiedere a rimborso)');
    if (anno + 2 > INPS.anno) avvisi.push(`Contributi calcolati con i valori INPS ${INPS.anno} anche per gli anni successivi: l'INPS pubblica i nuovi valori di solito a febbraio.`);
    return { ok: true, anni, eventi, avvisi, gestione, quotaAcconti: quotaAcc };
  }

  /* IRPEF del regime ordinario (TUIR artt. 11 e 13, c. 5 e 5-ter) */
  function irpef(reddito) {
    const lorda = cent(Math.min(reddito, 28000) * 0.23 + Math.max(0, Math.min(reddito, 50000) - 28000) * 0.33 + Math.max(0, reddito - 50000) * 0.43);
    let det = reddito <= 5500 ? 1265 : reddito <= 28000 ? 500 + 765 * (28000 - reddito) / 22500 : reddito <= 50000 ? 500 * (50000 - reddito) / 22000 : 0;
    if (reddito > 11000 && reddito <= 17000) det += 50;
    det = cent(det);
    return { lorda, detrazione: det, netta: cent(Math.max(0, lorda - det)) };
  }

  function confronto({ ricavi, coef, aliquota, costi, inpsAliquota, contributiFissi = null, addizionali }) {
    if (!num(ricavi) || !(ricavi > 0)) return err('Inserisci i ricavi o compensi.');
    if (!perc(coef) || coef === 0) return err('Il coefficiente di redditività deve essere tra 1 e 100.');
    if (aliquota !== 15 && aliquota !== 5) return err('L\'imposta sostitutiva è del 15% o del 5%.');
    if (!num(costi) || costi < 0) return err('Inserisci i costi effettivi (zero se non ce ne sono).');
    if (contributiFissi == null && !perc(inpsAliquota)) return err('L\'aliquota INPS deve essere tra 0 e 100.');
    if (contributiFissi != null && (!num(contributiFissi) || contributiFissi < 0)) return err('I contributi fissi non sono validi.');
    if (!num(addizionali) || addizionali < 0 || addizionali > 10) return err('Le addizionali devono essere tra 0 e 10%.');
    const rl = cent(ricavi * coef / 100);
    const cF = contributiFissi != null ? cent(contributiFissi) : cent(rl * inpsAliquota / 100);
    const impF = cent(Math.max(0, rl - cF)), isost = cent(impF * aliquota / 100);
    const forf = { reddito: rl, contributi: cF, imponibile: impF, imposta: isost, totale: cent(cF + isost) };
    const ro = cent(Math.max(0, ricavi - costi));
    const cO = contributiFissi != null ? cent(contributiFissi) : cent(ro * inpsAliquota / 100);
    const io = cent(Math.max(0, ro - cO)), ir = irpef(io), addiz = cent(io * addizionali / 100);
    const ord = { reddito: ro, contributi: cO, imponibile: io, ...ir, addizionali: addiz, totale: cent(cO + ir.netta + addiz) };
    const avvisi = [];
    if (ricavi > 100000) avvisi.push('Ricavi oltre 100.000 euro: il regime forfetario cessa già dall\'anno in corso (art. 1, c. 71, L. 190/2014).');
    else if (ricavi > 85000) avvisi.push('Ricavi oltre 85.000 euro: il regime forfetario non si applica dall\'anno successivo (art. 1, c. 54 e 71, L. 190/2014).');
    return { ok: true, ricavi, coef, aliquota, forf, ord, differenza: cent(ord.totale - forf.totale), avvisi };
  }

  return { INPS, GESTIONI, contributi, accontiImposta, simula, irpef, confronto };
})();
if (typeof module !== 'undefined') module.exports = CFORF;
