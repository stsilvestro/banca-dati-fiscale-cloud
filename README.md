# Banca dati fiscale – aggiornamento in cloud

Script per aggiornare in cloud, con GitHub Actions, una banca dati di fonti fiscali pubbliche italiane: prassi dell'Agenzia delle Entrate, INPS, MEF, Normattiva, Gazzetta Ufficiale e altre fonti istituzionali.

## Aggiornamento automatico

Il workflow `.github/workflows/aggiorna.yml` ("Aggiorna banca dati") gira da solo:

- **ogni giorno:** notizie e Gazzetta Ufficiale (feed RSS);
- **ogni lunedì:** prassi AdE, INPS e MEF, vettori della ricerca per significato, esportazione dei testi su Google Drive (solo i file cambiati);
- **il primo lunedì del mese:** anche norme vigenti, collezioni Normattiva, delibere comunali, SARI, ATECO, vigenza e schede operative.

Il database (`indice.sqlite.gz`) e i vettori stanno su Google Drive, nella cartella "Banca dati fiscale - motore". A ogni esecuzione vengono scaricati, aggiornati e ricaricati; la versione precedente finisce in "Banca dati fiscale - motore (precedente)". I testi per la chat sono nella cartella "Banca dati fiscale".

L'accesso a Drive è nel secret `RCLONE_CONF` (configurazione di rclone), mai nel repository. Il riepilogo di ogni esecuzione compare nella pagina del run e in `ultimo_riepilogo.md` su Drive.

Gli script in `scripts/` sono una copia di quelli della skill locale "banca-dati-fiscale": se cambiano sul PC vanno ricopiati qui.

## Prova delle fonti

`prova_fonti.py` verifica che ogni fonte risponda anche dai server cloud. Per eseguirla vai su **Actions → Prova fonti dal cloud → Run workflow**. Il risultato compare nel log e nell'allegato `risultati-prova-fonti`.

Lo script usa solo la libreria standard di Python e fa una richiesta per fonte, a un secondo di distanza.

## Sito della banca dati (Cloudflare Pages)

Dopo ogni aggiornamento il workflow rigenera i dati della pagina (`scripts/esporta_pagina.py`) e pubblica il sito sul progetto Cloudflare Pages `banca-dati-studio`.

- `sito/pagina/`: la pagina (`index.html`) e i file scritti a mano: indice per materie, testate delle voci, link SEAC (solo titoli e indirizzi) e dati dell'OCR. Le modifiche alla pagina si fanno qui, con un commit.
- `sito/functions/_middleware.js`: accesso riservato con nome e password.
- Secret di GitHub necessari:
  - `CLOUDFLARE_API_TOKEN`: token con il permesso "Cloudflare Pages: Edit";
  - `CLOUDFLARE_ACCOUNT_ID`;
  - `SITO_UTENTI`: un utente per riga, nella forma `nome:password`. Viene copiato a ogni pubblicazione nelle variabili segrete del progetto Pages.
- Senza `SITO_UTENTI` il sito risponde "non configurato" e resta chiuso a tutti.
