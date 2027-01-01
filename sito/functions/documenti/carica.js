// Caricamento dei documenti dello studio dal sito (pulsante «Carica documenti» nella pagina Fonti).
// - L'accesso lo controlla già functions/_middleware.js (nome e password del sito): senza accesso risponde 401.
// - Il file arriva come corpo della richiesta (non multipart), il nome nell'intestazione x-nome.
// - Il file viene parcheggiato in Cloudflare KV (binding DOCUMENTI). Il primo giro notturno lo preleva,
//   lo copia nella cartella Drive «Banca dati fiscale - Documenti dello studio» e lo mette nella banca dati.
// - Il sito non ha mai accesso a Google Drive.
const MAX = 25 * 1024 * 1024; // limite di un valore KV
const AMMESSE = [".pdf", ".docx", ".txt"];

function risposta(status, dati) {
  return new Response(JSON.stringify(dati), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });
}
const errore = (status, testo) => risposta(status, { ok: false, errore: testo });

// Nome di file sicuro: niente percorsi, caratteri di controllo o «..»; al massimo 120 caratteri, estensione conservata.
// Stesse regole di nome_sicuro in scripts/documenti_studio.py.
export function nomeSicuro(s) {
  let n = String(s || "").split(/[\\/]/).pop();
  n = n.replace(/[\u0000-\u001f\u007f]/g, "").replace(/\.\.+/g, ".").trim();
  n = n.replace(/^\.+/, "").trim();
  if (!n) return "";
  const i = n.lastIndexOf(".");
  const est = i > 0 && n.length - i <= 10 ? n.slice(i) : "";
  let c = Array.from(n.slice(0, n.length - est.length)); // per carattere: niente emoji spezzate
  if (c.length + est.length > 120) c = c.slice(0, 120 - est.length);
  // al massimo 200 byte: i nomi di file più lunghi di 255 byte non si possono scrivere su disco
  const byte = (s) => new TextEncoder().encode(s).length;
  while (c.length && byte(c.join("") + est) > 200) c.pop();
  return c.join("") + est;
}

function estensione(n) {
  const i = n.lastIndexOf(".");
  return i >= 0 ? n.slice(i).toLowerCase() : "";
}

export async function onRequestPost({ request, env }) {
  const origine = request.headers.get("origin");
  if (origine && origine !== new URL(request.url).origin) return errore(403, "Richiesta non ammessa");

  if (!env || !env.DOCUMENTI) return errore(503, "Caricamento non ancora attivo");

  let nome = "";
  try { nome = nomeSicuro(decodeURIComponent(request.headers.get("x-nome") || "")); } catch { nome = ""; }
  if (!nome) return errore(400, "Manca il nome del documento");
  if (!AMMESSE.includes(estensione(nome))) return errore(415, "Formato non ammesso: carica un file PDF, Word (.docx) o di testo (.txt)");

  const lung = request.headers.get("content-length");
  if (lung === null || !/^\d+$/.test(lung)) return errore(400, "Dimensione del documento sconosciuta");
  const dim = Number(lung);
  if (dim > MAX) return errore(413, "Documento troppo grande: il massimo è 25 MB");
  if (dim === 0 || !request.body) return errore(400, "Il documento è vuoto");

  const quando = new Date().toISOString();
  const caso = Array.from(crypto.getRandomValues(new Uint8Array(6)), (b) => "abcdefghijklmnopqrstuvwxyz0123456789"[b % 36]).join("");
  const chiave = "doc:" + quando.replace(/:/g, "") + "-" + caso;
  try {
    // lo stream passa direttamente al KV: poca CPU anche per file grandi
    await env.DOCUMENTI.put(chiave, request.body, { metadata: { nome, dim, quando } });
  } catch {
    return errore(500, "Caricamento non riuscito: riprova tra poco");
  }
  return risposta(200, { ok: true, nome });
}
