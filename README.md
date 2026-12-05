# Banca dati fiscale – aggiornamento in cloud

Script per aggiornare in cloud, con GitHub Actions, una banca dati di fonti fiscali pubbliche italiane: prassi dell'Agenzia delle Entrate, INPS, MEF, Normattiva, Gazzetta Ufficiale e altre fonti istituzionali.

## Prova delle fonti

`prova_fonti.py` verifica che ogni fonte risponda anche dai server cloud. Per eseguirla vai su **Actions → Prova fonti dal cloud → Run workflow**. Il risultato compare nel log e nell'allegato `risultati-prova-fonti`.

Lo script usa solo la libreria standard di Python e fa una richiesta per fonte, a un secondo di distanza.
