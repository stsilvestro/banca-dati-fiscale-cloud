// Accesso al sito dello studio.
// - La pagina iniziale (la landing) è libera.
// - La banca dati (banca-dati.html) e l'archivio chiedono nome e password nella pagina /accesso,
//   ogni volta: il pulsante "Accedi" della landing porta sempre al modulo, e tornare alla pagina
//   iniziale chiude l'accesso. L'accesso vale per la sessione del browser e al massimo 8 ore.
// Gli utenti sono nella variabile segreta SITO_UTENTI del progetto Cloudflare Pages, una riga o un ";" per utente:
//   nome:password;altronome:altrapassword
// La variabile viene copiata dal secret SITO_UTENTI di GitHub a ogni pubblicazione. Senza utenti il sito resta chiuso.
// Il gettone di accesso è firmato con una chiave ricavata da SITO_UTENTI: cambiando le password gli accessi aperti decadono.
const enc = new TextEncoder();
const COOKIE = "bdf_accesso";
const DURATA = 8 * 60 * 60; // secondi
const SICUREZZA = {
  "cache-control": "no-store",
  "x-robots-tag": "noindex",
  "x-frame-options": "DENY",
  "referrer-policy": "same-origin",
};

async function impronta(s) { return new Uint8Array(await crypto.subtle.digest("SHA-256", enc.encode(s))); }
async function uguali(a, b) { // confronto a tempo costante sulle impronte
  const [x, y] = await Promise.all([impronta(a), impronta(b)]);
  let d = 0; for (let i = 0; i < x.length; i++) d |= x[i] ^ y[i];
  return d === 0;
}
const b64 = (u8) => btoa(String.fromCharCode(...u8)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
async function firma(utenti, testo) {
  const k = await crypto.subtle.importKey("raw", await impronta("bdf-accesso|" + utenti.join(";")), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return b64(new Uint8Array(await crypto.subtle.sign("HMAC", k, enc.encode(testo))));
}
async function gettone(utenti) {
  const scade = Math.floor(Date.now() / 1000) + DURATA;
  return scade + "." + await firma(utenti, String(scade));
}
async function gettoneValido(utenti, g) {
  const [scade, f] = String(g || "").split(".");
  if (!/^\d+$/.test(scade || "") || !f || Number(scade) < Date.now() / 1000) return false;
  return uguali(f, await firma(utenti, scade));
}
function leggiCookie(request) {
  for (const p of (request.headers.get("cookie") || "").split(";")) {
    const i = p.indexOf("=");
    if (i > 0 && p.slice(0, i).trim() === COOKIE) return p.slice(i + 1).trim();
  }
  return "";
}
const chiudi = () => `${COOKIE}=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Strict`;

// solo indirizzi interni del sito, per non rimandare altrove dopo l'accesso
function destinazione(v) {
  v = String(v || "");
  return /^\/[A-Za-z0-9._\-\/]*(\#[A-Za-z0-9._\-=?&%]*)?$/.test(v) && !v.startsWith("//") ? v : "/banca-dati.html";
}
const escH = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function paginaAccesso(dopo, errore) {
  const html = `<!DOCTYPE html>
<html lang="it"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>Accesso · Banca dati fiscale di studio</title>
<link rel="icon" href="/favicon.ico">
<style>
:root{color-scheme:light;--ink:#0f172a;--mute:#475569;--rule:#e2e8f0;--navy:#1e3a8a;--ice:#f8fafc}
*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:grid;place-items:center;padding:24px 16px;background:radial-gradient(1000px 400px at 15% -10%,rgb(30 58 138/.08),transparent),var(--ice);color:var(--ink);font:16px/1.55 Inter,ui-sans-serif,system-ui,"Segoe UI",sans-serif}
main{width:min(420px,100%);background:#fff;border:1px solid var(--rule);border-radius:16px;padding:32px 28px;box-shadow:0 1px 2px rgb(15 23 42/.05),0 20px 40px -24px rgb(15 23 42/.25)}
.logo{width:40px;height:40px;border-radius:10px;background:var(--navy);color:#fff;display:grid;place-items:center;font-weight:700;font-size:20px}
h1{font-size:24px;line-height:1.2;letter-spacing:-.015em;margin:18px 0 6px}
p{margin:0 0 20px;color:var(--mute);font-size:15px}
label{display:block;font-size:14px;font-weight:600;margin:16px 0 6px}
input{width:100%;min-height:46px;padding:10px 12px;font:inherit;color:inherit;background:#fff;border:1px solid #cbd5e1;border-radius:10px}
input:focus-visible,button:focus-visible,a:focus-visible{outline:2px solid var(--navy);outline-offset:2px}
button{width:100%;min-height:46px;margin-top:24px;border:0;border-radius:10px;background:var(--navy);color:#fff;font:inherit;font-weight:600;cursor:pointer}
button:hover{background:#1a3279}
.err{margin:0 0 4px;padding:10px 12px;border-radius:10px;background:#fef2f2;border:1px solid #fecaca;color:#991b1b;font-size:14px}
.torna{display:inline-block;margin-top:20px;color:var(--navy);font-size:14px;font-weight:500}
</style></head>
<body><main>
<div class="logo" aria-hidden="true">§</div>
<h1>Area riservata</h1>
<p>Inserisci il nome e la password dello studio per aprire la banca dati.</p>
${errore ? `<p class="err" role="alert">${escH(errore)}</p>` : ""}
<form method="post" action="/accesso">
<input type="hidden" name="dopo" value="${escH(dopo)}">
<label for="nome">Nome</label>
<input id="nome" name="nome" autocomplete="username" autocapitalize="none" spellcheck="false" required autofocus>
<label for="password">Password</label>
<input id="password" name="password" type="password" autocomplete="current-password" required>
<button type="submit">Entra</button>
</form>
<a class="torna" href="/">← Torna alla pagina iniziale</a>
</main></body></html>`;
  return new Response(html, {
    status: errore ? 401 : 200,
    headers: { ...SICUREZZA, "content-type": "text/html; charset=utf-8", "set-cookie": chiudi() },
  });
}

// file della landing, visibili senza password
function pubblico(path) {
  return path === "/" || path === "/index.html" || path === "/favicon.ico" || path.startsWith("/next/");
}

export async function onRequest({ request, env, next }) {
  const url = new URL(request.url);
  const path = url.pathname;

  // connettore MCP per claude.ai: ha una sua chiave (MCP_CHIAVE), controllata in functions/mcp/[[percorso]].js.
  // Solo /mcp e /mcp/...: i dati in /mcp-dati/ restano protetti dalla password del sito.
  if (path === "/mcp" || path.startsWith("/mcp/")) return next();

  if (pubblico(path)) {
    const res = await next();
    const out = new Response(res.body, res);
    out.headers.set("x-robots-tag", "noindex"); // il sito non compare nei motori di ricerca
    // tornare alla pagina iniziale chiude l'accesso: per rientrare si reinseriscono le credenziali
    if (path === "/" || path === "/index.html") out.headers.append("set-cookie", chiudi());
    return out;
  }

  const utenti = String(env.SITO_UTENTI || "").split(/[;\n]/).map(s => s.trim()).filter(s => s.indexOf(":") > 0);
  if (!utenti.length) return new Response("Sito non ancora configurato: mancano gli utenti (SITO_UTENTI).", { status: 503, headers: { ...SICUREZZA, "content-type": "text/plain; charset=utf-8" } });

  if (path === "/accesso" || path === "/accesso/") {
    if (request.method === "POST") {
      let dati;
      try { dati = await request.formData(); } catch { dati = new FormData(); }
      const nome = String(dati.get("nome") || ""), pw = String(dati.get("password") || "");
      const dopo = destinazione(dati.get("dopo"));
      let ok = false;
      for (const r of utenti) {
        const j = r.indexOf(":");
        const a = await uguali(r.slice(0, j), nome), b = await uguali(r.slice(j + 1), pw);
        if (a && b) ok = true;
      }
      if (!ok) {
        await new Promise(r => setTimeout(r, 800)); // rallenta i tentativi a raffica
        return paginaAccesso(dopo, "Nome o password non corretti.");
      }
      // cookie di sessione (nessuna data: il browser lo cancella alla chiusura), comunque valido al massimo 8 ore
      return new Response(null, {
        status: 303,
        headers: { ...SICUREZZA, location: dopo, "set-cookie": `${COOKIE}=${await gettone(utenti)}; Path=/; HttpOnly; Secure; SameSite=Strict` },
      });
    }
    // ogni apertura del modulo chiude l'eventuale accesso precedente: le credenziali vanno sempre reinserite
    return paginaAccesso(destinazione(url.searchParams.get("dopo")), "");
  }

  if (await gettoneValido(utenti, leggiCookie(request))) {
    const res = await next();
    const out = new Response(res.body, res);
    out.headers.set("cache-control", "private, no-store"); // mai nelle cache, né condivise né del browser
    out.headers.set("x-robots-tag", "noindex");
    return out;
  }

  // senza accesso: le pagine portano al modulo, i file di dati rispondono 401
  const pagina = request.method === "GET" && (request.headers.get("accept") || "").includes("text/html");
  if (pagina) return new Response(null, { status: 303, headers: { ...SICUREZZA, location: "/accesso?dopo=" + encodeURIComponent(path) } });
  return new Response("Accesso riservato allo studio.", { status: 401, headers: { ...SICUREZZA, "content-type": "text/plain; charset=utf-8" } });
}
