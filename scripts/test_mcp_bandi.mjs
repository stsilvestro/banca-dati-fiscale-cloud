// Prova di elenco_bandi del connettore MCP (sito/functions/mcp/[[percorso]].js).
// Uso: node --test scripts/test_mcp_bandi.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const src = readFileSync(new URL("../sito/functions/mcp/[[percorso]].js", import.meta.url), "utf8");
const mod = await import("data:text/javascript;base64," + Buffer.from(src).toString("base64"));

const FILE = JSON.stringify({
  n: 3, oggi: "2026-12-28", aggiornato: "18/12/2026", fonte: "Fonte di prova",
  bandi: [
    { id: "1", t: "Bando Alfa per le imprese", e: "Ente finto", r: ["*"] },
    { id: "2", t: "Bando Beta", e: "Ente finto", r: ["Campania"], dc: "2027-01-31" },
    { id: "3", t: "Bando Gamma", e: "Ente finto", r: ["Veneto"], at: ["47.71"] },
  ],
});
const CHIAVE = "x".repeat(30);

function ambiente(conFile = true) {
  const ASSETS = {
    async fetch(u) {
      const p = new URL(String(u.url || u)).pathname;
      if (conFile && p === "/mcp-dati/bandi.json") return new Response(FILE, { headers: { "content-type": "application/json" } });
      if (conFile && p === "/mcp-dati/bandi.rpc.txt") return new Response(JSON.stringify(FILE).slice(1, -1));
      return new Response("no", { status: 404 });
    },
  };
  return { MCP_CHIAVE: CHIAVE, ASSETS };
}

async function grezza(corpo, env = ambiente()) {
  const request = new Request("https://banca-dati-studio.pages.dev/mcp", {
    method: "POST", headers: { "content-type": "application/json", authorization: "Bearer " + CHIAVE },
    body: JSON.stringify(Array.isArray(corpo) ? corpo : { jsonrpc: "2.0", id: 1, ...corpo }),
  });
  return mod.onRequest({ request, env, params: {} });
}
const invia = async (corpo, env) => (await (await grezza(corpo, env)).json()).result;
const chiama = (argomenti, env) => invia({ method: "tools/call", params: { name: "elenco_bandi", arguments: argomenti } }, env);

test("elenco_bandi json restituisce il file identico", async () => {
  const res = await chiama({ formato: "json" });
  assert.ok(!res.isError);
  assert.equal(res.content[0].text, FILE);
});

test("elenco_bandi testo dà solo il numero", async () => {
  const res = await chiama({});
  assert.ok(!res.isError);
  const t = res.content[0].text;
  assert.match(t, /Bandi aperti o di prossima apertura: 3/);
  assert.match(t, /18\/12\/2026/);
  assert.doesNotMatch(t, /Bando Alfa/);
});

test("file mancante → isError", async () => {
  const res = await chiama({ formato: "json" }, ambiente(false));
  assert.equal(res.isError, true);
  assert.match(res.content[0].text, /^Errore della banca dati: /);
});

test("tools/list contiene elenco_bandi", async () => {
  const res = await invia({ method: "tools/list", params: {} });
  const s = res.tools.find(x => x.name === "elenco_bandi");
  assert.ok(s);
  assert.deepEqual(s.annotations, { readOnlyHint: true, openWorldHint: false });
  assert.deepEqual(s.inputSchema.properties.formato.enum, ["testo", "json"]);
});

test("json: risposta JSON-RPC valida con id e intestazioni", async () => {
  const r = await grezza({ id: "abc", method: "tools/call", params: { name: "elenco_bandi", arguments: { formato: "json" } } });
  assert.equal(r.status, 200);
  assert.match(r.headers.get("content-type"), /application\/json/);
  const m = await r.json();
  assert.equal(m.jsonrpc, "2.0");
  assert.equal(m.id, "abc");
  assert.equal(m.result.content[0].type, "text");
  assert.equal(m.result.content[0].text, FILE);
});

test("json dentro un gruppo di richieste → errore, non un guasto", async () => {
  const r = await grezza([
    { jsonrpc: "2.0", id: 1, method: "ping" },
    { jsonrpc: "2.0", id: 2, method: "tools/call", params: { name: "elenco_bandi", arguments: { formato: "json" } } },
  ]);
  const m = await r.json();
  assert.equal(m.length, 2);
  assert.ok(m[1].error);
});
