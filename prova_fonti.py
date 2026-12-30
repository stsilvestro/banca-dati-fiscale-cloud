"""Prova di raggiungibilità delle fonti della banca dati fiscale.

Da eseguire sia sul PC sia in cloud (GitHub Actions), per capire se qualche sito
blocca i download dai server dei data center. Solo libreria standard.

Uso: python prova_fonti.py [--json risultati.json]
"""
import json, sys, time, urllib.request, urllib.error

UA = "Mozilla/5.0 (compatible; BancaDatiFiscale/1.0; uso professionale)"
NA = "https://api.normattiva.it/t/normattiva.api/bff-opendata/v1/api/v1"

FONTI = [
    ("AdE – elenco prassi", "https://www.agenziaentrate.gov.it/portale/normativa-e-prassi"),
    ("AdE – PDF circolare", "https://www.agenziaentrate.gov.it/portale/documents/20143/10360006/Circolare+n.+9+del+21+ottobre+2026.pdf/cfb98eb0-25b4-fc17-1e5f-88cd651d4a3b"),
    ("AdE – PDF risposta", "https://www.agenziaentrate.gov.it/portale/documents/20143/10506778/Risposta+n.+238_2026.pdf/49df749d-ed7a-a42b-1c28-c1694a96f8fc"),
    ("AdE – scheda informativa", "https://www.agenziaentrate.gov.it/portale/schede/agevolazioni/regime-di-adempimento-collaborativo/infogen-reg-adempimento-collaborativo"),
    ("INPS – elenco atti (API)", "https://www.inps.it/content/scorporati/search/jcr:content.search.2f636f6e74656e742f64616d2f696e70732d736974652f69742f73636f72706f726174692f636972636f6c6172692d652d6d65737361676769.30.35.67696f726e6f.44455343.636972636f6c6172692d652d6d65737361676769.695f.json"),
    ("INPS – circolare", "https://www.inps.it/it/it/inps-comunica/atti/circolari-messaggi-e-normativa/dettaglio.circolari-e-messaggi.2026.07.circolare-numero-81-del-24-07-2026_15335.html"),
    ("MEF – fiscalità locale", "https://www.finanze.gov.it/it/fiscalita/fiscalita-regionale-e-locale/"),
    ("MEF – PDF circolare", "https://www.finanze.gov.it/export/sites/finanze/.galleries/Documenti/Fiscalita-locale/Circolare-n.-2-DF-del-2026-IPT-Art.-10-bis-D.-L.-n.-38-del-2026_sito.pdf"),
    ("MEF – delibere comunali (CSV)", "https://www1.finanze.gov.it/finanze2/dipartimentopolitichefiscali/fiscalitalocale/nuova_imu/dati/download_csv_IMU.php?tipo=D&anno=2026"),
    ("Normattiva – sito", "https://www.normattiva.it/"),
    ("Normattiva – API open data", NA + "/collections/collection-predefinite"),
    ("Gazzetta Ufficiale – RSS", "https://www.gazzettaufficiale.it/rss/SG"),
    ("Gazzetta Ufficiale – atto", "https://www.gazzettaufficiale.it/eli/id/2026/12/01/26G00243/sg"),
    ("AdER – novità", "https://www.agenziaentrateriscossione.gov.it/it/il-gruppo/lagenzia-comunica/novita/Legge-n.-113-2026-piu-tempo-per-la-Rottamazione-degli-enti-territoriali/"),
    ("CNDCEC – documenti", "https://commercialisti.it/documenti-studio/"),
    ("SUAP – impresainungiorno", "https://www.impresainungiorno.gov.it/web/l-impresa-e-il-comune/attestazione-requisiti-suap"),
    ("SARI – scheda", "https://supportospecialisticori.infocamere.it/sariWeb/na?scheda=16.9.19"),
    ("ATECO – API", "https://ateco.infocamere.it/api/public/codice-ateco/sezioni"),
    ("Notizie – FiscoOggi RSS", "https://www.fiscooggi.it/portale/o/fisco-oggi/rss/normativa-e-prassi"),
    ("Notizie – IPSOA RSS", "https://www.ipsoa.it/RSS-Feeds/Fisco.aspx"),
    ("Notizie – Eutekne RSS", "https://www.eutekne.info/rss.ashx"),
    ("Notizie – FiscoeTasse RSS", "https://www.fiscoetasse.com/feed"),
    ("Notizie – Sole 24 Ore RSS", "https://www.ilsole24ore.com/rss/norme-e-tributi.xml"),
    ("Notizie – Comm. Telematico RSS", "https://www.commercialistatelematico.com/feed"),
    ("Notizie – Informazione Fiscale RSS", "https://www.informazionefiscale.it/spip.php?page=backend"),
    ("Notizie – Adnkronos Economia RSS", "https://www.adnkronos.com/RSS_Economia.xml"),
    ("Notizie – Adnkronos Lavoro RSS", "https://www.adnkronos.com/RSS_Labitalia.xml"),
    ("Bandi – MIMIT incentivi RSS", "https://www.mimit.gov.it/it/incentivi?format=feed&type=rss"),
    ("Bandi – Invitalia imprese", "https://www.invitalia.it/per-le-imprese/incentivi-e-strumenti"),
    ("Bandi – Invitalia nuove imprese", "https://www.invitalia.it/per-chi-vuole-fare-impresa/incentivi-e-strumenti"),
    ("Bandi – Regione Campania FESR feed", "https://prfesr2127.regione.campania.it/category/opportunita-e-bandi/feed/"),
    ("Bandi – Sviluppo Campania", "https://bandi.sviluppocampania.it/Pagine/Home-Portale.aspx"),
    ("Bandi – CCIAA Napoli RSS", "https://na.camcom.it/rss.xml"),
    ("Bandi – CCIAA Napoli pagina", "https://na.camcom.it/bandi"),
    ("Bandi – Portale Agevolazioni feed", "https://portaleagevolazioni.eu/feed/"),
    ("Bandi – incentivi.gov.it (controllo)", "https://www.incentivitalia.gov.it/open-data/incentivi/OpenData_Incentivi.json"),
]

SEGNI_BLOCCO = ("captcha", "access denied", "request rejected", "cf-chl", "attention required",
                "are you a robot", "bot detection", "the requested url was rejected", "incapsula")


def prova(nome, url):
    t0 = time.time()
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "it-IT,it"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            corpo = r.read(400_000)
            stato, tipo = r.status, r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        corpo, stato, tipo = e.read(20_000) if e.fp else b"", e.code, e.headers.get("Content-Type", "")
    except Exception as e:
        return {"fonte": nome, "url": url, "esito": "ERRORE", "dettaglio": f"{type(e).__name__}: {e}"[:200],
                "secondi": round(time.time() - t0, 1)}
    testo = corpo[:20_000].decode("utf-8", "replace").lower()
    bloccato = any(s in testo for s in SEGNI_BLOCCO)
    if stato == 200 and not bloccato and len(corpo) > 500:
        esito = "OK"
    elif stato in (401, 403, 429) or bloccato:
        esito = "BLOCCATO"
    else:
        esito = "DUBBIO"
    return {"fonte": nome, "url": url, "esito": esito, "http": stato, "tipo": tipo.split(";")[0],
            "byte": len(corpo), "secondi": round(time.time() - t0, 1)}


def main():
    ris = []
    for nome, url in FONTI:
        r = prova(nome, url)
        ris.append(r)
        print(f"{r['esito']:9} {r.get('http', '-')!s:4} {r.get('byte', 0):>8} B {r['secondi']:>5}s  {nome}"
              + (f"  ({r['dettaglio']})" if "dettaglio" in r else ""), flush=True)
        time.sleep(1)
    ok = sum(r["esito"] == "OK" for r in ris)
    print(f"\n{ok}/{len(ris)} fonti raggiungibili")
    if "--json" in sys.argv:
        json.dump(ris, open(sys.argv[sys.argv.index("--json") + 1], "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
