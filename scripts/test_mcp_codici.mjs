// Prova di cerca_codice_tributo del connettore MCP (sito/functions/mcp/[[percorso]].js).
// Uso: node --test scripts/test_mcp_codici.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const src = readFileSync(new URL("../sito/functions/mcp/[[percorso]].js", import.meta.url), "utf8");
const mod = await import("data:text/javascript;base64," + Buffer.from(src).toString("base64"));

function fnv(s) {
  let h = 0x811c9dc5;
  for (const b of new TextEncoder().encode(s)) { h ^= b; h = Math.imul(h, 0x01000193) >>> 0; }
  return h >>> 0;
}
const NCT = 64, NCI = 512, NCN = 64, pad = (n, l) => String(n).padStart(l, "0");

const VOCI = {
  "111E": { n: "Ritenute IRPEF enti pubblici", rt: 1,
    u: [["ep", "", "D", "Ritenute IRPEF enti pubblici", "dal 1° gennaio 2017 soppresso e confluito nel codice tributo 100E"]],
    r: [["d10", "12", "2016-12-01", "Soppressione del codice 111E", "https://esempio.it/r12", "Ritenute IRPEF"]] },
  "3800": { n: "IRAP saldo", rt: 1,
    u: [["erel", "Erario", "D", "IRAP saldo"], ["elide", "Erario", "E", "Imposta regionale sulle attività produttive saldo"]],
    r: [["d64", "46", "2026-11-23", "Istituzione dei codici tributo per l'IRAP", "https://esempio.it/r46", "IRAP – saldo"]] },
  "3801": { n: "IRAP acconto", rt: 0, u: [["erel", "Erario", "D", "IRAP acconto"]], r: [] },
  "DM10": { n: "DM10 attivi, passivi, insoluti", rt: 0, u: [["erel", "INPS", "E", "DM10 attivi, passivi, insoluti"]], r: [] },
  "AF": { n: "Artigiani e commercianti - contributi sul minimale", rt: 0, u: [["erel", "INPS", "E", "Artigiani e commercianti"]], r: [] },
  "9999": { n: "Solo nelle risoluzioni", rt: 1, u: [], r: [["d64", "46", "2026-11-23", "Istituzione", "https://esempio.it/r46", "Solo nelle risoluzioni"]] },
  "R000": { n: "Codice citato spesso", rt: 30, u: [], r: Array.from({ length: 10 }, (_, i) => [`d${i}`, String(i), "2020-01-01", "T", "", ""]) },
};
const PAROLE = { irap: ["3800,3", "3801,3"], saldo: ["3800,3"], acconto: ["3801,3"], attivit: ["3800,1"] };

function file(opz = {}) {
  const f = {};
  f["ct/info.json"] = { agg: "2026-12-25", codici: 5, risoluzioni: 2, attese: ["erel", "elide", "36bis", "locali", "inps", "accise", "ep"], pezzi: [NCT, NCI, NCN], lettere: ["AF"],
    tabelle: Object.fromEntries(Object.entries({
      erel: { nome: "Codici tributo erariali e regionali", modello: "F24", data: "2026-11-24", letta: "2026-12-25", pagina: "https://ade/erel", n: 1613 },
      elide: { nome: "Codici F24 ELIDE", modello: "F24 ELIDE", data: "2026-11-24", letta: "2026-12-25", n: 260 },
      "36bis": { nome: "36-bis", modello: "F24", data: "2026-10-02", letta: "2026-12-25", n: 1888 },
      locali: { nome: "Locali", modello: "F24", data: "2026-03-27", letta: "2026-12-25", n: 87 },
      inps: { nome: "Causali INPS", modello: "F24 sezione INPS", data: "2026-11-11", letta: "2026-12-25", n: 256 },
      accise: { nome: "Accise", modello: "F24 Accise", data: "2026-10-27", letta: "2026-12-25", n: 627 },
      ep: { nome: "Codici tributo F24 EP", modello: "F24 EP", data: "2026-10-01", letta: "2026-12-25", pagina: "https://ade/ep", n: 528 },
    }).filter(([k]) => !(opz.senza || []).includes(k))) };
  for (const [c, v] of Object.entries(VOCI)) (f[`ct/c/${pad(fnv(c) % NCT, 2)}.json`] ||= {})[c] = v;
  for (const [w, v] of Object.entries(PAROLE)) (f[`ct/i/${pad(fnv(w) % NCI, 4)}.json`] ||= {})[w] = v;
  const MOD = { erel: "F24", elide: "F24 ELIDE", ep: "F24 EP" };
  for (const [c, v] of Object.entries(VOCI)) (f[`ct/n/${pad(fnv(c) % NCN, 2)}.json`] ||= {})[c] = [v.n, [...new Set(v.u.map(u => MOD[u[0]]))]];
  if (opz.vuoto) return {};
  return f;
}

const CHIAVE = "x".repeat(30);
function env(opz) {
  const F = file(opz);
  return { MCP_CHIAVE: CHIAVE, ASSETS: { async fetch(u) {
    const p = new URL(String(u.url || u)).pathname.replace(/^\/mcp-dati\//, "");
    return p in F ? new Response(JSON.stringify(F[p]), { headers: { "content-type": "application/json" } }) : new Response("no", { status: 404 });
  } } };
}
async function rpc(method, params, opz) {
  const request = new Request("https://banca-dati-studio.pages.dev/mcp", {
    method: "POST", headers: { authorization: "Bearer " + CHIAVE, "content-type": "application/json" },
    body: JSON.stringify({ jsonrpc: "2.0", id: 1, method, params }),
  });
  return (await (await mod.onRequest({ request, env: env(opz), params: {} })).json()).result;
}
async function cerca(cerca, opz, extra = {}) {
  const r = await rpc("tools/call", { name: "cerca_codice_tributo", arguments: { cerca, ...extra } }, opz);
  return r;
}
const testo = async (q, opz, extra) => { const r = await cerca(q, opz, extra); assert.ok(!r.isError, r.content[0].text); return r.content[0].text; };

test("codice F24 EP con nota di soppressione e risoluzione", async () => {
  const t = await testo("111E");
  assert.match(t, /Codice 111E: Ritenute IRPEF enti pubblici/);
  assert.match(t, /Modello F24 EP/);
  assert.match(t, /soppresso e confluito nel codice tributo 100E/);
  assert.match(t, /Ris\. n\. 12 del 2016-12-01/);
  assert.match(t, /\[d10\]/);
  assert.match(t, /compare solo in quella del modello F24 EP/);
  assert.match(t, /https:\/\/ade\/ep/);
});

test("minuscole e spazi", async () => {
  assert.match(await testo("  111e "), /Codice 111E/);
});

test("codice del modello F24 ordinario: uso a debito e niente avviso", async () => {
  const t = await testo("3800");
  assert.match(t, /Modello F24 ·/);
  assert.match(t, /Modello F24 ELIDE/);
  assert.match(t, /si usa solo per versare importi a debito/);
  assert.match(t, /sia per versare importi a debito sia per usare crediti in compensazione/);
  assert.match(t, /Descrizione in questa tabella: Imposta regionale sulle attività produttive saldo/);
  assert.doesNotMatch(t, /compare solo/);
});

test("codice solo nelle risoluzioni", async () => {
  const t = await testo("9999");
  assert.match(t, /Non compare nelle tabelle ufficiali consultate/);
});

test("codice non trovato: non vuol dire soppresso", async () => {
  const t = await testo("1234");
  assert.match(t, /1234 non compare/);
  assert.match(t, /non vuol dire che sia soppresso o inesistente/);
});

test("più codici insieme", async () => {
  const t = await testo("3800, 3801");
  assert.match(t, /Codice 3800/);
  assert.match(t, /Codice 3801/);
});

test("ricerca per parole: il codice con tutte le parole prima", async () => {
  const t = await testo("IRAP saldo");
  assert.match(t, /1\. 3800 — IRAP saldo · Modello F24, F24 ELIDE/);
  assert.match(t, /2\. 3801 — IRAP acconto/);
});

test("ricerca per parole: non legge le voci complete", async () => {
  const letti = [];
  const e = env();
  const f = e.ASSETS.fetch;
  e.ASSETS.fetch = async (u) => { letti.push(new URL(String(u.url || u)).pathname); return f(u); };
  const request = new Request("https://banca-dati-studio.pages.dev/mcp", {
    method: "POST", headers: { authorization: "Bearer " + CHIAVE, "content-type": "application/json" },
    body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/call", params: { name: "cerca_codice_tributo", arguments: { cerca: "irap saldo" } } }),
  });
  await mod.onRequest({ request, env: e, params: {} });
  assert.ok(!letti.some(p => p.includes("/ct/c/")), letti.join(" "));
  assert.ok(letti.some(p => p.includes("/ct/n/")));
});

test("codici di sole lettere insieme ad altri codici", async () => {
  const t = await testo("DM10, AF");
  assert.match(t, /Codice DM10/);
  assert.match(t, /Codice AF:/);
});

test("codice di sole lettere mancante è segnalato", async () => {
  const t = await testo("AF CF");
  assert.match(t, /Codice AF:/);
  assert.match(t, /CF non compare/);
});

test("oltre 5 codici: i successivi sono segnalati", async () => {
  const t = await testo("3800 3801 111E 9999 DM10 AF");
  assert.match(t, /Codice DM10/);
  assert.doesNotMatch(t, /Codice AF:/);
  assert.match(t, /al massimo 5 codici.*AF/);
});

test("codice insieme a parole: scheda e risultati per parole", async () => {
  const t = await testo("acconto 3800");
  assert.match(t, /Codice 3800: IRAP saldo/);
  assert.match(t, /Codici tributo per «acconto 3800»/);
  assert.match(t, /3801 — IRAP acconto/);
});

test("formato json per la pagina della banca dati", async () => {
  const j = JSON.parse(await testo("111E", undefined, { formato: "json" }));
  assert.equal(j.aggiornato, "2026-12-25");
  assert.match(j.testo, /Codice 111E/);
  const k = JSON.parse(await testo("irap saldo", undefined, { formato: "json" }));
  assert.match(k.testo, /1\. 3800/);
});

test("parole senza risultati", async () => {
  assert.match(await testo("zzzzz parola"), /Nessun codice trovato/);
});

test("risoluzioni troncate", async () => {
  assert.match(await testo("R000"), /10 delle 30/);
});

test("tabelle non lette oggi", async () => {
  const t = await testo("3800", { senza: ["inps", "ep"] });
  assert.match(t, /Oggi non è stato possibile leggere: causali INPS, F24 EP/);
});

test("dati mancanti: errore", async () => {
  const r = await cerca("3800", { vuoto: true });
  assert.ok(r.isError);
});

test("cerca vuoto", async () => {
  assert.match(await testo(""), /Scrivi un codice/);
});

test("strumento elencato e citato nelle istruzioni", async () => {
  const l = await rpc("tools/list", {});
  const t = l.tools.find(x => x.name === "cerca_codice_tributo");
  assert.ok(t);
  assert.deepEqual(t.inputSchema.required, ["cerca"]);
  assert.equal(t.annotations.readOnlyHint, true);
  const i = await rpc("initialize", { protocolVersion: "2025-06-18" });
  assert.match(i.instructions, /cerca_codice_tributo/);
  assert.match(i.instructions, /non significa che sia soppresso/);
});
