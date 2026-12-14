// Pagina iniziale (la landing) libera; tutto il resto, cioè la banca dati e l'archivio, chiede nome e password (HTTP Basic, solo su HTTPS).
// Gli utenti sono nella variabile segreta SITO_UTENTI del progetto Cloudflare Pages, una riga o un ";" per utente:
//   nome:password;altronome:altrapassword
// La variabile viene copiata dal secret SITO_UTENTI di GitHub a ogni pubblicazione. Senza utenti il sito resta chiuso.
const enc = new TextEncoder();
async function impronta(s) { return new Uint8Array(await crypto.subtle.digest("SHA-256", enc.encode(s))); }
async function uguali(a, b) { // confronto a tempo costante sulle impronte
  const [x, y] = await Promise.all([impronta(a), impronta(b)]);
  let d = 0; for (let i = 0; i < x.length; i++) d |= x[i] ^ y[i];
  return d === 0;
}
function testo(msg, status, extra = {}) {
  return new Response(msg, { status, headers: { "content-type": "text/plain; charset=utf-8", "cache-control": "no-store", "x-robots-tag": "noindex", ...extra } });
}
// file della landing, visibili senza password; la banca dati (banca-dati.html) e l'archivio restano riservati
function pubblico(path) {
  return path === "/" || path === "/index.html" || path === "/favicon.ico" || path.startsWith("/next/");
}
export async function onRequest({ request, env, next }) {
  if (pubblico(new URL(request.url).pathname)) {
    const res = await next();
    const out = new Response(res.body, res);
    out.headers.set("x-robots-tag", "noindex"); // il sito non compare nei motori di ricerca
    return out;
  }
  const utenti = String(env.SITO_UTENTI || "").split(/[;\n]/).map(s => s.trim()).filter(s => s.indexOf(":") > 0);
  if (!utenti.length) return testo("Sito non ancora configurato: mancano gli utenti (SITO_UTENTI).", 503);
  const h = request.headers.get("Authorization") || "";
  if (h.startsWith("Basic ")) {
    let dec = "";
    try { dec = new TextDecoder().decode(Uint8Array.from(atob(h.slice(6).trim()), c => c.charCodeAt(0))); } catch { dec = ""; }
    const i = dec.indexOf(":");
    if (i > 0) {
      const nome = dec.slice(0, i), pw = dec.slice(i + 1);
      let ok = false;
      for (const r of utenti) {
        const j = r.indexOf(":");
        const a = await uguali(r.slice(0, j), nome), b = await uguali(r.slice(j + 1), pw);
        if (a && b) ok = true;
      }
      if (ok) {
        const res = await next();
        const out = new Response(res.body, res);
        out.headers.set("cache-control", "private, no-cache"); // mai nelle cache condivise
        return out;
      }
    }
  }
  return testo("Accesso riservato allo studio.", 401, { "www-authenticate": 'Basic realm="Banca dati fiscale di studio", charset="UTF-8"' });
}
