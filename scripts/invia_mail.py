"""Mail giornaliera con il riepilogo dell'aggiornamento della banca dati (Gmail, password per le app).

Legge <cartella dati>/riepilogo.md scritto da aggiorna_cloud.py e lo spedisce in HTML.
Variabili d'ambiente (segreti di GitHub): MAIL_UTENTE (casella Gmail mittente), MAIL_PASSWORD
(password per le app di Google), MAIL_A (destinatario; se manca si usa MAIL_UTENTE).
Facoltative: ESITO (stato del job: success/failure/cancelled), RUN_URL (link all'esecuzione).
Se mancano le credenziali non fa nulla (nessun errore): la mail è un di più, non deve fermare il workflow.
"""
from __future__ import annotations

import html
import os
import re
import smtplib
import sys
from email.message import EmailMessage
from pathlib import Path

SITO = "https://banca-dati-studio.pages.dev/banca-dati#archivio"


def inline(s: str) -> str:
    return html.escape(s)


def md_html(testo: str) -> str:
    """Markdown semplice del riepilogo (titoli, elenchi, tabella) in HTML con lo stile del sito."""
    out, tab = [], []

    def chiudi_tab():
        if not tab:
            return
        righe = [r for r in tab if not re.fullmatch(r"\|[-| ]+\|", r)]
        celle = [[c.strip() for c in r.strip("|").split("|")] for r in righe]
        h = "".join(f'<th style="text-align:left;padding:6px 8px;border-bottom:1px solid #d6e0ea;color:#4C6076;font-weight:600">{inline(c)}</th>' for c in celle[0])
        b = ""
        for r in celle[1:]:
            col = "#b42318" if r[1].startswith("ERRORE") else "#9a6700" if r[1].startswith("saltato") else "#1B2A3D"
            b += "<tr>" + "".join(
                f'<td style="padding:6px 8px;border-bottom:1px solid #eef2f6;vertical-align:top;color:{col if i == 1 else "#1B2A3D"}">{inline(c)}</td>'
                for i, c in enumerate(r)) + "</tr>"
        out.append(f'<table style="border-collapse:collapse;width:100%;font-size:13px">{"<tr>" + h + "</tr>" + b}</table>')
        tab.clear()

    lista = False
    for riga in testo.splitlines():
        if riga.startswith("|"):
            tab.append(riga)
            continue
        chiudi_tab()
        if riga.startswith("- "):
            if not lista:
                out.append('<ul style="padding-left:18px;margin:6px 0">')
                lista = True
            out.append(f'<li style="margin:3px 0">{inline(riga[2:])}</li>')
            continue
        if lista:
            out.append("</ul>")
            lista = False
        if riga.startswith("# "):
            continue  # il titolo è già nell'intestazione
        if riga.startswith("## "):
            out.append(f'<h2 style="font-family:Georgia,serif;font-weight:400;font-size:20px;color:#1B2A3D;margin:22px 0 6px">{inline(riga[3:])}</h2>')
        elif riga.strip():
            out.append(f'<p style="margin:6px 0;color:#4C6076">{inline(riga)}</p>')
    chiudi_tab()
    if lista:
        out.append("</ul>")
    return "\n".join(out)


def main():
    utente, password = os.environ.get("MAIL_UTENTE", "").strip(), os.environ.get("MAIL_PASSWORD", "").replace(" ", "")
    if not utente or not password:
        print("Mail non inviata: mancano i segreti MAIL_UTENTE e MAIL_PASSWORD.")
        return
    dest = os.environ.get("MAIL_A", "").strip() or utente
    base = Path(sys.argv[1] if len(sys.argv) > 1 else os.environ.get("BANCA_DATI_FISCALE", "dati"))
    rip = base / "riepilogo.md"
    esito = os.environ.get("ESITO", "success")
    run = os.environ.get("RUN_URL", "")
    testo = rip.read_text(encoding="utf-8") if rip.exists() else ""

    data = re.search(r"del (\d\d/\d\d/\d{4})", testo)
    data = data.group(1) if data else ""
    nuovi = re.search(r"## Nuovi atti: (\d+)(?: \(più (\d+) notizie\))?", testo)
    n_atti, n_news = (int(nuovi.group(1)), int(nuovi.group(2) or 0)) if nuovi else (0, 0)
    n_err = len(re.findall(r"\| ERRORE", testo))

    if esito != "success" or not testo:
        oggetto = f"Banca dati: aggiornamento NON riuscito {data}".strip()
        avviso = ("L'aggiornamento non è arrivato alla fine" + (" (annullato)" if esito == "cancelled" else "")
                  + ": il database e il sito potrebbero non contenere le novità di oggi.")
    else:
        oggetto = f"Banca dati {data}: {n_atti} nuovi atti" + (f" e {n_news} notizie" if n_news else "")
        if n_err:
            oggetto += f" ({n_err} fonte con errore)" if n_err == 1 else f" ({n_err} fonti con errore)"
        avviso = ""

    # nella mail prima i nuovi atti, poi l'esito delle fonti; niente percorsi della macchina di GitHub
    vista = re.sub(r"(Banca dati|Cartella|in): /home/runner/\S+", r"\1", testo)
    parti = re.split(r"(?m)^(?=## )", vista)
    vista = "".join([x for x in parti if x.startswith("## Nuovi atti")] + [x for x in parti if not x.startswith("## Nuovi atti")])

    corpo = f"""<!doctype html><html><body style="margin:0;background:#eef2f6;font-family:Inter,Segoe UI,Arial,sans-serif;color:#1B2A3D">
<div style="max-width:720px;margin:0 auto;padding:24px">
<div style="background:#fff;border:1px solid #d6e0ea;border-radius:20px;padding:24px 26px">
<p style="margin:0;font-size:11px;font-weight:700;letter-spacing:.2em;text-transform:uppercase;color:#6B7F94">Banca dati fiscale di studio</p>
<h1 style="font-family:Georgia,serif;font-weight:400;font-size:28px;margin:6px 0 4px">Aggiornamento del {html.escape(data or "giorno")}</h1>
{f'<p style="margin:10px 0;padding:10px 12px;border-radius:12px;background:#fdecea;color:#b42318">{html.escape(avviso)}</p>' if avviso else ''}
{md_html(vista) if testo else '<p>Riepilogo non disponibile.</p>'}
<p style="margin:22px 0 0"><a href="{SITO}" style="display:inline-block;background:#2B5480;color:#fff;text-decoration:none;padding:10px 18px;border-radius:999px">Apri la banca dati</a>
{f'&nbsp; <a href="{html.escape(run)}" style="color:#2B5480">Dettagli dell&#39;esecuzione</a>' if run else ''}</p>
</div>
<p style="font-size:12px;color:#6B7F94;margin:12px 4px">Mail automatica inviata dopo l'aggiornamento notturno (e dopo quello delle delibere del sabato).</p>
</div></body></html>"""

    m = EmailMessage()
    m["Subject"], m["From"], m["To"] = oggetto, f"Banca dati fiscale <{utente}>", dest
    m.set_content(testo or avviso or "Riepilogo non disponibile.")
    m.add_alternative(corpo, subtype="html")
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as s:
        s.login(utente, password)
        s.send_message(m)
    print(f"Mail inviata: {oggetto}")


if __name__ == "__main__":
    main()
