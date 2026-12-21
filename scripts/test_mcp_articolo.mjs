// Prova del tool leggi_articolo del connettore MCP (sito/functions/mcp/[[percorso]].js).
// Uso: node scripts/test_mcp_articolo.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const src = readFileSync(new URL("../sito/functions/mcp/[[percorso]].js", import.meta.url), "utf8");
const mod = await import("data:text/javascript;base64," + Buffer.from(src).toString("base64"));

const HTML = `<!DOCTYPE html><html lang="it"><head><meta charset="utf-8"><title>Titolo prova</title><style>.barra{display:flex}</style></head><body><nav class="barra" aria-label="Articolo"><a href="/x">Torna alla voce</a><a class="p" href="y.pdf">Scarica il PDF</a></nav><h1>Titolo prova</h1><p>Primo paragrafo.</p><p>Secondo.</p><script>var z={a:1};</script></body></html>`;
const RIV = { data: "2026-12-21", copertina: { titolo: "C" }, articoli: [{ rubrica: "In primo piano", titolo: "A1", testo: "Testo A1", fonti: [{ titolo: "Circ. 1/E", url: "https://x" }] }] };

let chiamate = 0;
const ASSETS = {
  async fetch(u) {
    chiamate++;
    const p = new URL(String(u.url || u)).pathname;
    if (p === "/articoli/prova-uno.html") return new Response(HTML, { headers: { "content-type": "text/html" } });
    if (p === "/rivista/2026-12-21.json") return new Response(JSON.stringify(RIV), { headers: { "content-type": "application/json" } });
    return new Response("no", { status: 404 });
  },
};
const CHIAVE = "x".repeat(30);
const env = { MCP_CHIAVE: CHIAVE, ASSETS };

async function rpc(method, params) {
  const request = new Request("https://banca-dati-studio.pages.dev/mcp", {
    method: "POST",
    headers: { authorization: "Bearer " + CHIAVE, "content-type": "application/json" },
    body: JSON.stringify({ jsonrpc: "2.0", id: 1, method, params }),
  });
  const r = await mod.onRequest({ request, env, params: {} });
  return (await r.json()).result;
}
const leggi = async id => {
  const r = await rpc("tools/call", { name: "leggi_articolo", arguments: { id } });
  assert.ok(!r.isError, "nessun isError per " + id);
  return r.content[0].text;
};

const lista = await rpc("tools/list", {});
assert.ok(lista.tools.some(t => t.name === "leggi_articolo"), "leggi_articolo in tools/list");

let t = await leggi("studio:prova-uno");
assert.match(t, /^TITOLO: Titolo prova/);
assert.ok(t.includes("Primo paragrafo.") && t.includes("Secondo."), "paragrafi presenti");
assert.ok(!t.includes("{") && !t.includes("<p>") && !t.includes("Scarica il PDF") && !t.includes("Torna alla voce"), "niente stile, tag o barra: " + t);

t = await leggi("rivista:2026-12-21:1");
for (const s of ["TITOLO: A1", "RUBRICA: In primo piano", "Testo A1", "- Circ. 1/E — https://x"]) assert.ok(t.includes(s), s + " in " + t);

for (const id of ["rivista:2026-12-21:5", "studio:manca"]) assert.match(await leggi(id), /Articolo non trovato/, id);

chiamate = 0;
for (const id of ["studio:../x", "rivista:21-12-2026:1", "boh", "rivista:2026-12-21:0", "studio:"]) assert.match(await leggi(id), /Identificativo non valido/, id);
assert.equal(chiamate, 0, "nessuna lettura con id non validi");

console.log("test_mcp_articolo: tutto ok");
