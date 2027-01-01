// Prova della funzione di caricamento dei documenti dello studio (sito/functions/documenti/carica.js).
// Uso: node --test scripts/test_documenti_carica.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const src = readFileSync(new URL("../sito/functions/documenti/carica.js", import.meta.url), "utf8");
const mod = await import("data:text/javascript;base64," + Buffer.from(src).toString("base64"));

function finto() {
  const messi = [];
  return {
    messi,
    DOCUMENTI: {
      async put(chiave, valore, opzioni) {
        // legge davvero lo stream, come farebbe Cloudflare
        const byte = valore && typeof valore.getReader === "function" ? new Uint8Array(await new Response(valore).arrayBuffer()) : valore;
        messi.push({ chiave, byte, metadata: (opzioni || {}).metadata });
      },
    },
  };
}

function richiesta(nome, corpo, extra = {}) {
  const headers = { "content-type": "application/octet-stream", ...extra.headers };
  if (nome !== null) headers["x-nome"] = encodeURIComponent(nome);
  if (corpo !== null && !("content-length" in headers)) headers["content-length"] = String(corpo.length);
  return new Request("https://banca-dati-studio.pages.dev/documenti/carica", {
    method: "POST", headers, body: corpo, duplex: "half",
  });
}

const PDF = new TextEncoder().encode("%PDF-1.4 prova");

test("carica un pdf", async () => {
  const env = finto();
  const r = await mod.onRequestPost({ request: richiesta("Circolare 1.pdf", PDF), env });
  assert.equal(r.status, 200);
  const j = await r.json();
  assert.equal(j.ok, true);
  assert.equal(j.nome, "Circolare 1.pdf");
  assert.equal(env.messi.length, 1);
  assert.equal(env.messi[0].metadata.nome, "Circolare 1.pdf");
  assert.equal(env.messi[0].metadata.dim, PDF.length);
  assert.match(env.messi[0].chiave, /^doc:\d{4}-\d{2}-\d{2}T[\d.]+Z-[a-z0-9]{6}$/);
  assert.deepEqual([...env.messi[0].byte], [...PDF]);
});

test("senza binding", async () => {
  const r = await mod.onRequestPost({ request: richiesta("a.pdf", PDF), env: {} });
  assert.equal(r.status, 503);
  assert.equal((await r.json()).errore, "Caricamento non ancora attivo");
});

test("estensione non ammessa", async () => {
  const env = finto();
  const r = await mod.onRequestPost({ request: richiesta("foto.jpg", PDF), env });
  assert.equal(r.status, 415);
  assert.equal(env.messi.length, 0);
});

test("troppo grande", async () => {
  const env = finto();
  const r = await mod.onRequestPost({ request: richiesta("a.pdf", PDF, { headers: { "content-length": "26214401" } }), env });
  assert.equal(r.status, 413);
  assert.equal(env.messi.length, 0);
});

test("file vuoto", async () => {
  const env = finto();
  const r = await mod.onRequestPost({ request: richiesta("a.pdf", new Uint8Array(0)), env });
  assert.equal(r.status, 400);
  assert.equal(env.messi.length, 0);
});

test("nome mancante", async () => {
  const env = finto();
  const r = await mod.onRequestPost({ request: richiesta(null, PDF), env });
  assert.equal(r.status, 400);
  assert.equal(env.messi.length, 0);
});

test("altra origine rifiutata", async () => {
  const env = finto();
  const r = await mod.onRequestPost({ request: richiesta("a.pdf", PDF, { headers: { origin: "https://altro.example" } }), env });
  assert.equal(r.status, 403);
  assert.equal(env.messi.length, 0);
});

test("stessa origine accettata", async () => {
  const env = finto();
  const r = await mod.onRequestPost({ request: richiesta("a.txt", PDF, { headers: { origin: "https://banca-dati-studio.pages.dev" } }), env });
  assert.equal(r.status, 200);
});

test("nomeSicuro", () => {
  const lungoB = mod.nomeSicuro("è".repeat(150) + ".pdf");
  assert.ok(new TextEncoder().encode(lungoB).length <= 200, "al massimo 200 byte");
  assert.ok(lungoB.endsWith(".pdf"));
  assert.ok(!mod.nomeSicuro("😀".repeat(110) + ".pdf").includes("\uFFFD"), "nessun carattere spezzato");
  assert.equal(mod.nomeSicuro("../../a/b\\c.pdf"), "c.pdf");
  assert.equal(mod.nomeSicuro("Nota ènte.docx"), "Nota ènte.docx");
  assert.equal(mod.nomeSicuro(".."), "");
  assert.equal(mod.nomeSicuro("a\u0000b.txt"), "ab.txt");
  const lungo = mod.nomeSicuro("x".repeat(300) + ".pdf");
  assert.equal(lungo.length, 120);
  assert.ok(lungoB.endsWith(".pdf"));
});

test("nome con percorso viene ripulito", async () => {
  const env = finto();
  const r = await mod.onRequestPost({ request: richiesta("../segreti/Nota.docx", PDF), env });
  assert.equal(r.status, 200);
  assert.equal(env.messi[0].metadata.nome, "Nota.docx");
});
