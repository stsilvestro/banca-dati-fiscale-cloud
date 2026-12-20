/* Calcoli delle locazioni (funzioni pure, nessun accesso alla pagina). Prove: node --test scripts/test_calcoli_locazioni.mjs
   - Adeguamento ISTAT del canone: variazione tendenziale FOI senza tabacchi pubblicata dall'ISTAT × percentuale del contratto
     (L. 392/1978, art. 32: non oltre il 75% per gli usi diversi dall'abitativo). Con la cedolare secca l'aggiornamento è
     sospeso (D.Lgs. 23/2011, art. 3, comma 11).
   - Imposta di registro: testo unico D.Lgs. 1 agosto 2025, n. 123, in vigore dal 1/1/2027 (art. 205). Tariffa Parte I art. 5:
     fondi rustici 0,50%, immobili strumentali 1%, ogni altro caso 2%; Nota I riduzione per l'intera durata (immobili urbani)
     pari a metà del tasso legale × annualità; Nota II minimo 67 €. Art. 17 (30 giorni dalla data dell'atto), art. 21
     (annualità e proroghe entro 30 giorni), art. 44 (operazioni IVA), art. 45 (arrotondamento all'euro).
     Cedolare secca: il registro non è dovuto (D.Lgs. 23/2011, art. 3, comma 2). */
const CLOC = (() => {
  const MESI = ['gennaio', 'febbraio', 'marzo', 'aprile', 'maggio', 'giugno', 'luglio', 'agosto', 'settembre', 'ottobre', 'novembre', 'dicembre'];
  const ALIQUOTE = { abitativo: 2, strumentale: 1, rustico: 0.5 };
  const MINIMO = 67;
  const INIZIO_TU = '2027-01-01';
  const cent = x => Math.round(x * 100) / 100;
  const euro = x => Math.round(Math.round(x * 100) / 100); // art. 45 c.1: sotto 50 centesimi per difetto, altrimenti per eccesso
  const p2 = n => String(n).padStart(2, '0');
  const iso = d => `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}`;
  const data = s => { const [y, m, d] = String(s).split('-').map(Number); return new Date(y, m - 1, d); };
  const nomeMese = am => { const [y, m] = am.split('-').map(Number); return `${MESI[m - 1]} ${y}`; };
  const mesiTra = (a, b) => { const [ya, ma] = a.split('-').map(Number), [yb, mb] = b.split('-').map(Number); return (yb - ya) * 12 + mb - ma; };
  const valido = x => typeof x === 'number' && isFinite(x) && x > 0;

  function adeguamentoIstat(d, foi, oggi) {
    const no = errore => ({ ok: false, errore, avvisi: [] });
    if (d.cedolare) return no('Con la cedolare secca l\'aggiornamento del canone, anche ISTAT, è sospeso per tutta la durata dell\'opzione (D.Lgs. 23/2011, art. 3, comma 11).');
    if (!valido(d.canone)) return no('Indicare il canone annuo attuale.');
    if (![75, 100].includes(d.percentuale)) return no('Indicare la percentuale prevista dal contratto (75% o 100%).');
    if (!/^\d{4}-\d{2}$/.test(d.meseRif || '')) return no('Indicare il mese ISTAT di riferimento.');
    const v = foi && foi.var12 ? foi.var12[d.meseRif] : undefined;
    if (typeof v !== 'number') return no(`Dato ISTAT di ${nomeMese(d.meseRif)} non disponibile: il calcolo non si può fare.`);
    const avvisi = [];
    const oggiMese = String(oggi || iso(new Date())).slice(0, 7);
    if (foi.ultimo && mesiTra(foi.ultimo, oggiMese) > 2) avvisi.push(`Tabella ISTAT non aggiornata: l'ultimo mese disponibile è ${nomeMese(foi.ultimo)}.`);
    if (v < 0) avvisi.push('Variazione negativa: controllare se il contratto prevede anche le riduzioni del canone.');
    if (d.uso === 'commerciale' && d.percentuale > 75) avvisi.push('Per gli immobili a uso diverso dall\'abitativo l\'aggiornamento non può superare il 75% della variazione ISTAT (L. 392/1978, art. 32), salvo i contratti di durata maggiore di quella legale.');
    const applicata = Math.round(v * d.percentuale * 10) / 1000;
    const nuovoAnnuo = cent(d.canone * (1 + applicata / 100));
    return { ok: true, variazione: v, applicata, nuovoAnnuo, nuovoMensile: cent(nuovoAnnuo / 12), avvisi };
  }

  function registroLocazione(d, opz) {
    const no = errore => ({ ok: false, errore, versamenti: [], avvisi: [] });
    const aliquota = ALIQUOTE[d.tipo];
    if (aliquota == null) return no('Indicare il tipo di immobile.');
    if (d.cedolare) return no('Con la cedolare secca scelta da tutti i locatori l\'imposta di registro non è dovuta, anche per proroghe e risoluzioni (D.Lgs. 23/2011, art. 3, comma 2).');
    if (d.ivaImponibile && d.tipo !== 'strumentale') return no('Locazione soggetta a IVA: l\'imposta di registro si applica in misura fissa (D.Lgs. 123/2025, art. 44, comma 1). Importo da verificare: non calcolato.');
    const durata = d.durata;
    if (!Number.isInteger(durata) || durata < 1 || durata > 30) return no('Indicare la durata in anni interi.');
    const canoni = d.canoni || [];
    if (canoni.length !== 1 && canoni.length !== durata) return no(`Per il canone a scaletta servono ${durata} canoni annui, uno per annualità.`);
    if (!canoni.every(valido)) return no('Indicare canoni annui maggiori di zero.');
    if (!/^\d{4}-\d{2}-\d{2}$/.test(d.inizio || '')) return no('Indicare la data di inizio.');
    const canone = i => canoni.length === 1 ? canoni[0] : canoni[i];
    const avvisi = [];
    const proroga = d.atto === 'proroga';
    const urbano = d.tipo !== 'rustico';
    let modo = d.modo === 'intera' ? 'intera' : 'annuale';
    if (!urbano && modo === 'annuale' && durata > 1) {
      avvisi.push('Per i fondi rustici l\'imposta si paga sui corrispettivi dell\'intera durata, senza riduzione: il pagamento annuale e la riduzione valgono solo per gli immobili urbani (art. 21, comma 3, e Tariffa art. 5, Nota I).');
    }
    if (!urbano || durata === 1) modo = 'intera';
    const primo = proroga ? d.inizio : (d.stipula || d.inizio);
    const scad = (base, anni) => { const x = data(base); x.setFullYear(x.getFullYear() + anni); x.setDate(x.getDate() + 30); return iso(opz.lavorativo ? opz.lavorativo(x) : x); };
    const codicePrimo = proroga ? '1504' : '1500';
    const fuori = s => s < INIZIO_TU;
    const nota = 'Regole precedenti (DPR 131/1986), non calcolato.';
    const versamenti = [];
    if (modo === 'intera') {
      const scadenza = scad(primo, 0);
      const base = cent(canoni.length === 1 ? canoni[0] * durata : canoni.reduce((a, b) => a + b, 0));
      if (fuori(scadenza)) return { ok: true, versamenti: [{ annualita: 1, scadenza, base, aliquota, riduzione: 0, imposta: null, codice: codicePrimo, calcolato: false, nota }], avvisi };
      let riduzione = 0;
      if (urbano && durata > 1) {
        const anno = Number(scadenza.slice(0, 4));
        const t = opz.tassoLegale(anno);
        if (typeof t !== 'number') return no(`Tasso legale ${anno} non disponibile: il calcolo per l'intera durata non si può fare.`);
        riduzione = Math.round(t / 2 * durata * 1000) / 1000;
      }
      const lorda = base * aliquota / 100;
      const imposta = Math.max(MINIMO, euro(lorda * (1 - riduzione / 100)));
      versamenti.push({ annualita: 1, scadenza, base, aliquota, riduzione, imposta, codice: codicePrimo, calcolato: true });
    } else {
      for (let i = 0; i < durata; i++) {
        const scadenza = i === 0 ? scad(primo, 0) : scad(d.inizio, i);
        const base = cent(canone(i));
        const codice = i === 0 ? codicePrimo : '1501';
        if (fuori(scadenza)) { versamenti.push({ annualita: i + 1, scadenza, base, aliquota, riduzione: 0, imposta: null, codice, calcolato: false, nota }); continue; }
        versamenti.push({ annualita: i + 1, scadenza, base, aliquota, riduzione: 0, imposta: Math.max(MINIMO, euro(base * aliquota / 100)), codice, calcolato: true });
      }
    }
    return { ok: true, versamenti, avvisi };
  }

  return { MESI, ALIQUOTE, MINIMO, INIZIO_TU, adeguamentoIstat, registroLocazione };
})();
if (typeof module !== 'undefined') module.exports = CLOC;
