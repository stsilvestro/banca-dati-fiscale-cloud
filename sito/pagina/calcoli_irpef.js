/* IRPEF: imposta netta e addizionali (funzioni pure, nessun accesso alla pagina).
   Prove: node --test scripts/test_calcoli_irpef.mjs
   Norme lette sul testo vigente (banca dati, Normattiva):
   - TUIR art. 11: scaglioni (23% fino a 28.000; 35% fino a 50.000 per il 2025, 33% dal 2026 per L. 199/2025; 43% oltre);
     c. 3: le detrazioni si scomputano fino a concorrenza dell'imposta lorda;
   - art. 12: detrazioni per familiari (coniuge, figli 21-29 anni o con disabilità, ascendenti conviventi);
   - art. 13: detrazioni per lavoro dipendente (c. 1, 1.1), pensione (c. 3, 3-bis), altri redditi (c. 5, 5-ter);
     il reddito complessivo per le detrazioni è al netto dell'abitazione principale (art. 12 c. 4-bis, 13 c. 6-bis);
   - art. 15: oneri detraibili al 19% (c. 1 lett. b, c; c. 3-bis oltre 120.000; c. 3-quater sanitarie e mutui sempre per intero);
   - art. 16-ter: limite complessivo degli oneri oltre 75.000 euro (esclusi sanitarie; esclusi i mutui contratti fino al 2024);
     c. 5-bis (dal 2026): oltre 200.000 euro, meno 440 euro sulle detrazioni al 19%;
   - L. 207/2024, art. 1 c. 4-9: somma che non concorre al reddito (fino a 20.000) e ulteriore detrazione (da 20.000 a 40.000);
   - D.Lgs. 360/1998 art. 1 (addizionale comunale) e D.Lgs. 446/1997 art. 50 (regionale): base = reddito complessivo al netto
     degli oneri deducibili, dovute solo se l'IRPEF netta è dovuta.
   Rapporti calcolati con quattro cifre decimali (art. 12 c. 4, art. 13 c. 6): arrotondati alla quarta cifra.
   Le aliquote regionali e comunali si inseriscono a mano (variano per ente e per anno). */
const CIRPEF = (() => {
  const cent = x => Math.round((x + Number.EPSILON) * 100) / 100;
  const r4 = x => Math.round(x * 10000) / 10000;
  const num = x => typeof x === 'number' && isFinite(x);
  const err = errore => ({ ok: false, errore });
  const ANNI = { 2025: [[28000, 0.23], [50000, 0.35], [Infinity, 0.43]], 2026: [[28000, 0.23], [50000, 0.33], [Infinity, 0.43]] };
  const FRANCHIGIA_SANITARIE = 129.11;

  function lorda(imponibile, anno) {
    let da = 0, tot = 0;
    for (const [fino, a] of ANNI[anno]) { if (imponibile > da) tot += (Math.min(imponibile, fino) - da) * a; da = fino; }
    return cent(tot);
  }

  /* addizionale a scaglioni: [{fino, aliquota%}], l'ultimo con fino null */
  function scaglioni(base, righe) {
    let da = 0, tot = 0;
    for (const r of righe || []) {
      const fino = r.fino == null ? Infinity : r.fino;
      if (base > da) tot += (Math.min(base, fino) - da) * r.aliquota / 100;
      da = fino;
    }
    return cent(tot);
  }

  /* art. 13: detrazione da lavoro; rc = reddito complessivo al netto dell'abitazione principale */
  function detrLavoro(rc, lav, anno) {
    const tipo = lav.tipo;
    if (tipo === 'dipendente' || tipo === 'pensione') {
      const gg = lav.giorni || 365, gAnno = anno % 4 === 0 ? 366 : 365, k = Math.min(gg, gAnno) / gAnno;
      let d, min;
      if (tipo === 'dipendente') {
        min = lav.tempoDeterminato ? 1380 : 690;
        if (rc <= 15000) d = 1955;
        else if (rc <= 28000) d = 1910 + 1190 * r4((28000 - rc) / 13000);
        else if (rc <= 50000) d = 1910 * r4((50000 - rc) / 22000);
        else d = 0;
        if (rc > 25000 && rc <= 35000) d += 65;
      } else {
        min = 713;
        if (rc <= 8500) d = 1955;
        else if (rc <= 28000) d = 700 + 1255 * r4((28000 - rc) / 19500);
        else if (rc <= 50000) d = 700 * r4((50000 - rc) / 22000);
        else d = 0;
        if (rc > 25000 && rc <= 29000) d += 50;
      }
      /* «ammontare effettivamente spettante»: il minimo si confronta con la detrazione già rapportata al periodo */
      const rapportata = d * k;
      return cent(rc <= (tipo === 'dipendente' ? 15000 : 8500) ? Math.max(rapportata, min) : rapportata);
    }
    if (tipo === 'autonomo') {
      let d;
      if (rc <= 5500) d = 1265;
      else if (rc <= 28000) d = 500 + 765 * r4((28000 - rc) / 22500);
      else if (rc <= 50000) d = 500 * r4((50000 - rc) / 22000);
      else d = 0;
      if (rc > 11000 && rc <= 17000) d += 50;
      return cent(d);
    }
    return 0;
  }

  function calcola(i) {
    if (!i || !ANNI[i.anno]) return err('Anno non gestito: sono previsti il 2025 e il 2026.');
    const anno = i.anno;
    const rc = i.reddito, ded = i.oneriDeducibili || 0, ab = i.abPrincipale || 0;
    if (!num(rc) || rc < 0) return err('Inserisci il reddito complessivo.');
    if (!num(ded) || ded < 0 || ded > rc) return err('Gli oneri deducibili non possono superare il reddito complessivo.');
    if (!num(ab) || ab < 0 || ab > rc) return err('Il reddito dell\'abitazione principale non può superare il reddito complessivo.');
    const lav = i.lavoro || { tipo: 'nessuno' };
    const imponibile = cent(rc - ded);
    const rcd = rc - ab;                       // reddito complessivo per le detrazioni
    const impLorda = lorda(imponibile, anno);
    const avvisi = [];
    const det = { lavoro: 0, ulteriore: 0, coniuge: 0, figli: 0, ascendenti: 0, oneri: 0, altre: 0 };

    det.lavoro = detrLavoro(rcd, lav, anno);

    /* L. 207/2024: solo lavoro dipendente (esclusi i pensionati) */
    let somma = 0;
    if (lav.tipo === 'dipendente') {
      const gg = lav.giorni || 365, gAnno = anno % 4 === 0 ? 366 : 365, k = Math.min(gg, gAnno) / gAnno;
      if (rcd <= 20000 && num(lav.redditoLavoroDip) && lav.redditoLavoroDip > 0) {
        const annualizzato = lav.redditoLavoroDip / k;
        const p = annualizzato <= 8500 ? 0.071 : annualizzato <= 15000 ? 0.053 : 0.048;
        somma = cent(lav.redditoLavoroDip * p);
      } else if (rcd > 20000 && rcd <= 40000) {
        det.ulteriore = cent((rcd <= 32000 ? 1000 : 1000 * r4((40000 - rcd) / 8000)) * k);
      }
    }

    /* art. 12 */
    const mesi = m => Math.max(0, Math.min(12, m == null ? 12 : m)) / 12;
    if (i.coniuge) {
      let d;
      if (rcd <= 15000) d = 800 - 110 * r4(rcd / 15000);
      else if (rcd <= 40000) d = 690;
      else if (rcd <= 80000) d = 690 * r4((80000 - rcd) / 40000);
      else d = 0;
      if (rcd > 29000 && rcd <= 29200) d += 10;
      else if (rcd > 29200 && rcd <= 34700) d += 20;
      else if (rcd > 34700 && rcd <= 35000) d += 30;
      else if (rcd > 35000 && rcd <= 35100) d += 20;
      else if (rcd > 35100 && rcd <= 35200) d += 10;
      det.coniuge = cent(d * mesi(i.coniuge.mesi));
    }
    const figli = i.figli || [];
    if (figli.length) {
      const tetto = 95000 + 15000 * (figli.length - 1), q = r4((tetto - rcd) / tetto);
      if (q > 0 && q < 1) det.figli = cent(figli.reduce((s, f) => s + 950 * q * ((f.perc == null ? 100 : f.perc) / 100) * mesi(f.mesi), 0));
    }
    const asc = i.ascendenti || [];
    if (asc.length) {
      const q = r4((80000 - rcd) / 80000);
      if (q > 0 && q < 1) det.ascendenti = cent(asc.reduce((s, a) => s + 750 * q * ((a.quota == null ? 100 : a.quota) / 100) * mesi(a.mesi), 0));
    }

    /* art. 15 e 16-ter */
    const o = i.oneri || {};
    const sanitarie = Math.max(0, (o.sanitarie || 0) - FRANCHIGIA_SANITARIE) * 0.19;
    const mutuo = Math.min(o.mutuoAbPrinc || 0, 4000);
    const altri = o.altri19 || 0;
    let limite = null;
    if (rcd > 75000) {
      const nf = Math.max(0, i.nFigliCarico || 0);
      const coef = i.figlioDisabile || nf > 2 ? 1 : nf === 2 ? 0.85 : nf === 1 ? 0.7 : 0.5;
      limite = (rcd <= 100000 ? 14000 : 8000) * coef;
    }
    const f3bis = rcd > 120000 ? Math.max(0, r4((240000 - rcd) / 120000)) : 1;
    let mutuoValido = mutuo, altriValido = altri;
    if (limite != null) {
      const mutuoNelLimite = o.mutuoDopo2024 ? mutuo : 0;
      let resto = limite;
      const m = Math.min(mutuoNelLimite, resto); resto -= m;
      const a = Math.min(altri, resto);
      mutuoValido = (mutuo - mutuoNelLimite) + m;
      altriValido = a;
    }
    let d19 = mutuoValido * 0.19 + altriValido * 0.19 * f3bis;
    if (anno >= 2026 && rcd > 200000) d19 = Math.max(0, d19 - 440);
    det.oneri = cent(sanitarie + d19);
    det.altre = cent(i.altreDetrazioni || 0);
    if (det.altre > 0) avvisi.push('Le altre detrazioni indicate a mano sono sommate senza controllare i limiti dell\'art. 16-ter e dell\'art. 15 c. 3-bis.');

    const totDet = cent(det.lavoro + det.ulteriore + det.coniuge + det.figli + det.ascendenti + det.oneri + det.altre);
    const usate = Math.min(totDet, impLorda);
    const netta = cent(impLorda - usate);

    /* addizionali: dovute solo se l'IRPEF netta è dovuta */
    let reg = 0, com = 0;
    if (netta > 0) {
      reg = scaglioni(imponibile, i.regionale);
      const c = i.comunale || {};
      if (!(num(c.soglia) && c.soglia > 0 && imponibile <= c.soglia)) com = scaglioni(imponibile, c.scaglioni);
    }

    avvisi.push('Il trattamento integrativo (ex bonus 100 euro) non è calcolato.');
    avvisi.push('Acconti e saldi non sono calcolati; l\'acconto dell\'addizionale comunale è il 30% di quella dell\'anno precedente.');
    avvisi.push('Non sono verificati i limiti di reddito dei familiari a carico (2.840,51 euro; 4.000 per i figli fino a 24 anni).');
    avvisi.push('I minimi delle detrazioni da lavoro (690, 1.380, 713 euro) sono applicati dopo aver rapportato la detrazione ai giorni di lavoro, come dice il testo dell\'art. 13: da verificare con le istruzioni dell\'anno.');
    if (somma > 0) avvisi.push(`Somma non imponibile di ${somma.toFixed(2).replace('.', ',')} euro (L. 207/2024): non riduce l'imposta, è erogata dal datore di lavoro.`);
    if (limite != null) avvisi.push(`Oltre 75.000 euro il limite degli oneri (art. 16-ter) è di ${limite.toLocaleString('it-IT')} euro; le spese sanitarie ne sono escluse.`);

    return {
      ok: true, anno, imponibile, redditoDetrazioni: rcd,
      imposta: { lorda: impLorda, netta },
      detrazioni: det, detrazioniTotali: totDet, detrazioniUsate: usate, somma,
      limite16ter: limite,
      addizionali: { regionale: reg, comunale: com },
      totale: cent(netta + reg + com), avvisi
    };
  }

  return { ANNI, calcola, lorda, scaglioni };
})();
if (typeof module !== 'undefined') module.exports = CIRPEF;
