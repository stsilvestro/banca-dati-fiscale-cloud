// Prova del connettore MCP sui documenti dello studio: nei risultati l'avviso «materiale interno» e nessun link vuoto.
// Uso: node --test scripts/test_mcp_documenti_studio.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const src = readFileSync(new URL("../sito/functions/mcp/[[percorso]].js", import.meta.url), "utf8");
const mod = await import("data:text/javascript;base64," + Buffer.from(src).toString("base64"));

// indice finto: qualunque pezzo dell'indice contiene la parola cercata, un solo atto (d5), documento dello studio
const META = { d5: { cat: "Documenti dello studio", tipo: "Documento dello studio", data: "2027-01-01", titolo: "Nota interna", fonte: "studio", testo: true } };
const TESTI = { d5: [["testo", "Procedura interna per il ravvedimento"]] };
const INFO = { aggiornato: "01/01/2027", atti: 10, categorie: ["Documenti dello studio", "Prassi"], tipi: ["Documento dello studio"] };
const ovunque = (v) => new Proxy({}, { get: (_, k) => (typeof k === "string" ? v : undefined) });
const ASSETS = {
  async fetch(u) {
    const p = new URL(String(u.url || u)).pathname.replace("/mcp-dati/", "");
    let d = null;
    if (p === "info.json") d = INFO;
    else if (p.startsWith("i/")) d = ovunque(["d5,1,0,2027,0"]);
    else if (p.startsWith("m/")) d = META;
    else if (p.startsWith("t/")) d = TESTI;
    return { ok: !!d, json: async () => d };
  },
};
const CHIAVE = "x".repeat(30);
const env = { MCP_CHIAVE: CHIAVE, ASSETS };

async function chiama(name, args) {
  const request = new Request("https://banca-dati-studio.pages.dev/mcp", {
    method: "POST", headers: { "content-type": "application/json", authorization: "Bearer " + CHIAVE },
    body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/call", params: { name, arguments: args } }),
  });
  const r = await (await mod.onRequest({ request, env, params: {} })).json();
  assert.ok(!r.result.isError, JSON.stringify(r));
  return r.result.content[0].text;
}

const AVVISO = "Materiale interno dello studio: non è norma né prassi";

test("cerca_atti segnala il materiale interno", async () => {
  const t = await chiama("cerca_atti", { parole: "ravvedimento", categoria: "Documenti dello studio" });
  assert.match(t, /\[d5\] Nota interna/);
  assert.ok(t.includes(AVVISO), t);
  assert.ok(!/Link:\s*$/m.test(t), "nessun link vuoto");
});

test("cerca_atti in json porta l'avviso", async () => {
  const j = JSON.parse(await chiama("cerca_atti", { parole: "ravvedimento", formato: "json" }));
  assert.equal(j.atti[0].avviso, AVVISO);
});

test("leggi_atto segnala il materiale interno", async () => {
  const t = await chiama("leggi_atto", { id: "d5" });
  assert.ok(t.includes(AVVISO), t);
  assert.ok(t.includes("Procedura interna"), t);
  assert.ok(!t.includes("Link ufficiale"), t);
});

test("leggi_atto con trova segnala il materiale interno", async () => {
  const t = await chiama("leggi_atto", { id: "d5", trova: "ravvedimento" });
  assert.ok(t.includes(AVVISO), t);
});

test("documento senza testo non rimanda a un link ufficiale", async () => {
  const vecchio = TESTI.d5;
  delete TESTI.d5;
  try {
    const t = await chiama("leggi_atto", { id: "d5" });
    assert.ok(!t.includes("apri il link ufficiale"), t);
  } finally { TESTI.d5 = vecchio; }
});
