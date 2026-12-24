// Prova di cerca_notizie del connettore MCP (sito/functions/mcp/[[percorso]].js): pagine con «salta».
// Uso: node --test scripts/test_mcp_notizie.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const src = readFileSync(new URL("../sito/functions/mcp/[[percorso]].js", import.meta.url), "utf8");
const mod = await import("data:text/javascript;base64," + Buffer.from(src).toString("base64"));

// 45 notizie finte, date decrescenti a partire da oggi (tutte dentro gli ultimi 60 giorni)
const oggi = Date.now();
const NOTIZIE = Array.from({ length: 45 }, (_, i) => {
  const d = new Date(oggi - i * 864e5).toISOString().slice(0, 10);
  return [`n${i + 1}`, d, "Testata prova", `Titolo ${i + 1}`, `Sintesi ${i + 1}`, `https://esempio.it/${i + 1}`];
});
const ASSETS = {
  async fetch(u) {
    const p = new URL(String(u.url || u)).pathname;
    if (p === "/mcp-dati/notizie.json") return new Response(JSON.stringify({ aggiornato: "2026-12-24", giorni: 60, n: NOTIZIE }), { headers: { "content-type": "application/json" } });
    return new Response("no", { status: 404 });
  },
};
const CHIAVE = "x".repeat(30);
const env = { MCP_CHIAVE: CHIAVE, ASSETS };

async function chiama(argomenti, chiave = CHIAVE) {
  const headers = { "content-type": "application/json" };
  if (chiave) headers.authorization = "Bearer " + chiave;
  const request = new Request("https://banca-dati-studio.pages.dev/mcp", {
    method: "POST", headers,
    body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/call", params: { name: "cerca_notizie", arguments: argomenti } }),
  });
  return mod.onRequest({ request, env, params: {} });
}
async function pagina(extra) {
  const r = await chiama({ parole: "", n: 20, formato: "json", ...extra });
  const res = (await r.json()).result;
  assert.ok(!res.isError, "nessun isError");
  return JSON.parse(res.content[0].text);
}

test("cerca_notizie senza salta", async () => {
  const p = await pagina({});
  assert.equal(p.trovate, 45);
  assert.equal(p.notizie.length, 20);
  assert.deepEqual(p.notizie.map(x => x.id), NOTIZIE.slice(0, 20).map(r => r[0]));
  assert.equal(p.notizie[0].url, "https://esempio.it/1");
});

test("salta 20, 40 e 100", async () => {
  let p = await pagina({ salta: 20 });
  assert.deepEqual(p.notizie.map(x => x.id), NOTIZIE.slice(20, 40).map(r => r[0]));
  assert.equal(p.salta, 20);
  p = await pagina({ salta: 40 });
  assert.equal(p.notizie.length, 5);
  assert.equal(p.notizie[0].id, "n41");
  p = await pagina({ salta: 100 });
  assert.equal(p.notizie.length, 0);
  assert.equal(p.trovate, 45);
});

test("salta negativo o non numerico vale 0", async () => {
  for (const salta of [-5, "boh"]) {
    const p = await pagina({ salta });
    assert.equal(p.notizie[0].id, "n1");
  }
});

test("salta in tools/list", async () => {
  const request = new Request("https://banca-dati-studio.pages.dev/mcp", {
    method: "POST", headers: { authorization: "Bearer " + CHIAVE, "content-type": "application/json" },
    body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list", params: {} }),
  });
  const r = await (await mod.onRequest({ request, env, params: {} })).json();
  const t = r.result.tools.find(x => x.name === "cerca_notizie");
  assert.equal(t.inputSchema.properties.salta.type, "integer");
});

test("senza chiave", async () => {
  const r = await chiama({ parole: "" }, "");
  assert.equal(r.status, 401);
});
