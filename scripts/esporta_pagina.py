#!/usr/bin/env python3
"""Esporta la banca dati locale (indice.sqlite) nei file JSON letti dalla pagina web
"Banca dati tributaria di studio": archivio/base.json, archivio/atti.json, archivio/testi/NNN.json.

Uso:  python esporta_pagina.py [--dir CARTELLA_BANCA_DATI] [--out CARTELLA_PAGINA]
La pagina (index.html) va messa nella cartella --out; poi si pubblica tutta la cartella.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

QUI = Path(__file__).resolve().parent

# ----------------------------------------------------------------- tassonomia
MATERIE = [
    ("t-red", "Imposte sui redditi", "T", None), ("t-red-irpef", "IRPEF e detrazioni", "T", "t-red"),
    ("t-red-ires", "IRES e reddito d'impresa", "T", "t-red"), ("t-red-dip", "Lavoro dipendente e sostituti", "T", "t-red"),
    ("t-red-aut", "Lavoro autonomo", "T", "t-red"), ("t-red-forf", "Regime forfettario", "T", "t-red"),
    ("t-red-cap", "Redditi finanziari e plusvalenze", "T", "t-red"),
    ("t-iva", "IVA", "T", None), ("t-iva-pres", "Presupposti e disciplina generale", "T", "t-iva"),
    ("t-iva-detr", "Detrazione e rettifiche", "T", "t-iva"), ("t-iva-fe", "Fattura elettronica e corrispettivi", "T", "t-iva"),
    ("t-iva-int", "Operazioni con l'estero", "T", "t-iva"), ("t-iva-es", "Aliquote ed esenzioni", "T", "t-iva"),
    ("t-iva-dich", "Liquidazioni, dichiarazione e rimborsi", "T", "t-iva"),
    ("t-irap", "IRAP", "T", None), ("t-irap-base", "IRAP", "T", "t-irap"),
    ("t-ind", "Altre imposte indirette", "T", None), ("t-ind-reg", "Registro, ipotecarie e catastali", "T", "t-ind"),
    ("t-ind-succ", "Successioni e donazioni", "T", "t-ind"), ("t-ind-bollo", "Bollo, accise e altri prelievi", "T", "t-ind"),
    ("t-loc", "Tributi locali", "T", None), ("t-loc-imu", "IMU", "T", "t-loc"), ("t-loc-altri", "Altri tributi locali", "T", "t-loc"),
    ("t-loc-del", "Delibere comunali", "T", "t-loc"),
    # macro-area P: "Area previdenza e lavoro" (separata dall'area tributaria)
    ("t-prev", "Previdenza e lavoro", "P", None), ("t-prev-contr", "Contributi e gestioni previdenziali", "P", "t-prev"),
    ("t-prev-prest", "Prestazioni, pensioni e ammortizzatori", "P", "t-prev"),
    ("t-prev-lav", "Rapporti di lavoro e incentivi all'occupazione", "P", "t-prev"),
    ("t-prev-naspi", "NASpI e DIS-COLL", "P", "t-prev"),
    ("t-prev-fam", "Assegno unico e assegni familiari", "P", "t-prev"),
    # macro-area A: "Area CAF e assistenza fiscale"
    ("f-caf", "Servizi CAF", "A", None), ("f-caf-730", "Modello 730 e assistenza fiscale", "A", "f-caf"),
    ("f-caf-isee", "ISEE e DSU", "A", "f-caf"), ("f-caf-imu", "IMU", "A", "f-caf"),
    ("f-caf-red", "RED, solleciti e dichiarazioni di responsabilità", "A", "f-caf"),
    ("f-caf-succ", "Successioni", "A", "f-caf"),
    ("t-ris", "Versamenti e riscossione", "T", None), ("t-ris-f24", "F24 e codici tributo", "T", "t-ris"),
    ("t-ris-comp", "Crediti e compensazioni", "T", "t-ris"), ("t-ris-ris", "Riscossione e rateazioni", "T", "t-ris"),
    ("t-cond", "Condoni e definizioni agevolate", "T", None),
    ("t-cond-rott", "Rottamazioni (definizione agevolata dei carichi)", "T", "t-cond"),
    ("t-cond-str", "Saldo e stralcio e annullamento dei debiti", "T", "t-cond"),
    ("t-cond-fisc", "Condoni fiscali, pace e tregua fiscale", "T", "t-cond"),
    ("t-cond-edil", "Condoni edilizi e sanatorie", "T", "t-cond"),
    ("t-acc", "Accertamento", "T", None), ("t-acc-acc", "Controlli e accertamento", "T", "t-acc"),
    ("t-acc-cpb", "Concordato preventivo biennale", "T", "t-acc"), ("t-acc-isa", "ISA", "T", "t-acc"),
    ("t-acc-coop", "Adempimento collaborativo", "T", "t-acc"), ("t-acc-adr", "Interpello, adesione e autotutela", "T", "t-acc"),
    ("t-san", "Sanzioni", "T", None), ("t-san-amm", "Sanzioni amministrative e ravvedimento", "T", "t-san"),
    ("t-san-pen", "Reati tributari", "T", "t-san"),
    ("t-cont", "Contenzioso", "T", None), ("t-cont-proc", "Processo tributario", "T", "t-cont"),
    ("t-agev", "Agevolazioni", "T", None), ("t-agev-edil", "Bonus edilizi", "T", "t-agev"),
    ("t-agev-inv", "Investimenti, ricerca e innovazione", "T", "t-agev"), ("t-agev-zes", "ZES e agevolazioni territoriali", "T", "t-agev"),
    ("t-agev-altri", "Altri crediti e contributi", "T", "t-agev"),
    ("t-int", "Fiscalità internazionale", "T", None), ("t-int-res", "Residenza e impatriati", "T", "t-int"),
    ("t-int-cfc", "CFC, transfer pricing e stabili organizzazioni", "T", "t-int"), ("t-int-gmt", "Imposta minima globale", "T", "t-int"),
    ("t-ets", "Terzo settore e sport", "T", None), ("t-ets-ets", "Enti del Terzo settore", "T", "t-ets"),
    ("t-ets-sport", "Sport dilettantistico", "T", "t-ets"),
    ("t-gen", "Disciplina generale", "T", None), ("t-gen-stat", "Statuto del contribuente", "T", "t-gen"),
    ("t-gen-anag", "Anagrafe e codici ente", "T", "t-gen"), ("t-gen-dich", "Dichiarazioni e adempimenti", "T", "t-gen"),
    ("t-gen-tu", "Testi unici", "T", "t-gen"), ("t-gen-altro", "Altro", "T", "t-gen"),
    ("c-bil", "Bilancio", "C", None), ("c-bil-norme", "Norme sul bilancio", "C", "c-bil"),
    ("c-bil-cons", "Consolidato", "C", "c-bil"), ("c-bil-ets", "Bilancio degli enti del Terzo settore", "C", "c-bil"),
    ("c-oic", "Principi OIC", "C", None), ("c-oic-att", "Principi OIC", "C", "c-oic"),
    ("c-ias", "IAS/IFRS", "C", None), ("c-ias-ifrs", "IAS/IFRS", "C", "c-ias"),
    ("c-rev", "Revisione legale", "C", None), ("c-rev-rev", "Revisione legale", "C", "c-rev"),
    ("c-scr", "Scritture contabili", "C", None), ("c-scr-libri", "Libri e scritture", "C", "c-scr"),
    ("s-tipi", "Tipi societari", "S", None), ("s-tipi-cap", "Società di capitali", "S", "s-tipi"),
    ("s-tipi-pers", "Società di persone", "S", "s-tipi"),
    ("s-ctrl", "Organi e controlli", "S", None), ("s-ctrl-coll", "Collegio sindacale e controlli", "S", "s-ctrl"),
    ("s-reg", "Registro delle imprese", "S", None), ("s-reg-tit", "Registro imprese e titolarità", "S", "s-reg"),
    ("s-reg-sari", "Pratiche Registro Imprese (SARI)", "S", "s-reg"), ("s-reg-ateco", "Codici ATECO", "S", "s-reg"),
    ("s-reg-suap", "SUAP e attività produttive", "S", "s-reg"),
    ("s-str", "Operazioni straordinarie", "S", None), ("s-str-fus", "Fusioni, scissioni, conferimenti", "S", "s-str"),
    ("s-str-liq", "Trasformazione e liquidazione", "S", "s-str"),
    ("s-cri", "Crisi d'impresa", "S", None), ("s-cri-neg", "Strumenti di regolazione della crisi", "S", "s-cri"),
    ("s-cri-fisc", "Crediti fiscali nella crisi", "S", "s-cri"), ("s-cri-sovr", "Sovraindebitamento", "S", "s-cri"),
]

# Indice alfabetico degli argomenti (vista "Indice"): voce, espressione su titolo + oggetto (senza accenti).
# È un indice di consultazione più fine della tassonomia per materie: un atto può stare in più argomenti.
INDICE = [
    ("accertamento", "Accertamento e controlli", r"accertament|controll[oi] (formal|automatizz|fiscal|preventiv)|avvis[oi] bonar|indagini finanziarie|redditometro|lettere di compliance|comunicazioni di anomalia"),
    ("acconti", "Acconti d'imposta", r"\bacconti?\b"),
    ("adesione", "Adesione, autotutela e contraddittorio", r"accertamento con adesione|autotutela|contraddittorio"),
    ("coop-compliance", "Adempimento collaborativo", r"adempimento collaborativo|cooperative compliance"),
    ("agricoltura", "Agricoltura e reddito agrario", r"agricol|coltivator|\biap\b|reddito agrario|reddito dominicale|allevament"),
    ("agriturismo", "Agriturismo", r"agrituris"),
    ("agroenergie", "Agroenergie e impianti agrivoltaici", r"agroenerg|agrivoltaic|agri-?voltaic|biogas|biometano|fotovoltaic\w* .{0,40}agricol"),
    ("ammortamenti", "Ammortamenti", r"ammortament"),
    ("antiriciclaggio", "Antiriciclaggio", r"riciclaggio|231/2007|titolare effettivo"),
    ("assegno-unico", "Assegno unico e assegni familiari", r"assegno unico|assegn[oi] (per il |al )?nucleo familiare|assegni familiari"),
    ("associati", "Associazione in partecipazione", r"associazion[ei] in partecipazione|associati in partecipazione"),
    ("autoveicoli", "Autoveicoli e tasse automobilistiche", r"autoveicol|autovettur|veicol[oi]|auto aziendal|tass[ae] automobilistic"),
    ("barriere", "Barriere architettoniche", r"barriere architettoniche"),
    ("colonnine", "Colonnine di ricarica dei veicoli elettrici", r"infrastruttur\w* di ricarica|colonnin|ricarica dei veicoli"),
    ("bilancio", "Bilancio d'esercizio", r"bilancio d'esercizio|bilancio di esercizio|nota integrativa|deposito del bilancio|redazione del bilancio"),
    ("bonus-facciate", "Bonus facciate", r"bonus facciate|facciate"),
    ("bonus-mobili", "Bonus mobili ed elettrodomestici", r"bonus mobili|arredo|grandi elettrodomestici"),
    ("bonus-verde", "Bonus verde", r"bonus verde|sistemazione a verde"),
    ("catasto", "Catasto e rendite catastali", r"catast|rendita catastale|docfa|accatastament"),
    ("cedolare", "Cedolare secca", r"cedolare secca"),
    ("cu", "Certificazione unica e sostituti d'imposta", r"certificazione unica|\bcu\b|sostitut[oi] d'imposta|\b770\b"),
    ("cessione-crediti", "Cessione del credito e sconto in fattura", r"cessione del credito|cessione dei crediti|sconto in fattura|opzione per la cessione"),
    ("cococo", "Collaborazioni coordinate e Gestione separata", r"collaborazion[ei] coordinat|co\.?co\.?co|parasubordinat|gestione separata"),
    ("ateco", "Codici ATECO", r"\bateco\b|codice attivita"),
    ("codici-tributo", "Codici tributo e modello F24", r"codic[ei] tributo|\bf24\b|modell[oi] di versamento"),
    ("compensazione", "Compensazione dei crediti", r"compensazion"),
    ("cpb", "Concordato preventivo biennale", r"concordato preventivo biennale|\bcpb\b"),
    ("condominio", "Condominio", r"condomin"),
    ("condoni-edilizi", "Condoni edilizi e sanatorie", r"condon\w* ediliz|sanatoria edilizia|abusi edilizi|salva casa|accertamento di conformita"),
    ("conservazione", "Conservazione elettronica dei documenti", r"conservazione (sostitutiva|elettronica|digitale|dei documenti)|documenti informatici"),
    ("contabilita-cassa", "Contabilità semplificata e regime di cassa", r"contabilita semplificata|regime di cassa|criterio di cassa|imprese minori"),
    ("contenzioso", "Contenzioso tributario", r"contenzios|processo tributario|giustizia tributaria|ricors[oi]|corte di giustizia tributaria"),
    ("contributi", "Contributi previdenziali (artigiani, commercianti, professionisti)", r"contribut[oi] (previdenzial|obbligatori|dovut|ivs)|gestione (artigiani|commercianti)|\bivs\b|contribuzione|minimale|massimale contributiv"),
    ("corrispettivi", "Corrispettivi telematici", r"corrispettiv|registratori telematici|scontrin"),
    ("crediti-imposta", "Crediti d'imposta", r"credit[oi] d'imposta"),
    ("cripto", "Cripto-attività", r"cripto|crypto|valute virtuali"),
    ("crisi", "Crisi d'impresa e sovraindebitamento", r"crisi d'impresa|crisi di impresa|composizione negoziata|insolvenz|liquidazione giudiziale|concordato preventivo(?! biennale)|sovraindebitamento|transazione fiscale"),
    ("detr-famiglia", "Detrazioni per carichi di famiglia", r"familiari a carico|carichi di famiglia|figli a carico|detrazion[ei] per (figli|coniuge|familiari)"),
    ("lavoro-dip", "Lavoro dipendente: redditi, detrazioni e misure", r"lavoro dipendente|lavoratori dipendenti|cuneo fiscale|trattamento integrativo|redditi di lavoro|detassazion|straordinari|lavoro notturno"),
    ("dich-redditi", "Dichiarazione dei redditi", r"dichiarazion[ei] dei redditi|modello redditi|\b730\b|precompilat|unico (persone|societa)"),
    ("dich-iva", "Dichiarazione IVA e liquidazioni periodiche", r"dichiarazione (annuale )?iva|liquidazion[ei] (periodic|iva)|\blipe\b"),
    ("diritto-annuale", "Diritto annuale della Camera di commercio", r"diritto annuale"),
    ("dogane", "Dogane e accise", r"dogan|accis"),
    ("durc", "DURC e regolarità contributiva", r"\bdurc\b|regolarita contributiva"),
    ("ecobonus", "Ecobonus", r"ecobonus|riqualificazione energetica|risparmio energetico|efficienza energetica"),
    ("erogazioni", "Erogazioni liberali", r"erogazion[ei] liberal|liberalit"),
    ("estero-iva", "IVA: operazioni con l'estero", r"intracomunitar|intrastat|esportazion|importazion|esterometro|operazioni con l'estero|\boss\b|one stop shop|dichiarazion[ei] d'intento|lettere d'intento|plafond"),
    ("fattura-el", "Fatturazione elettronica", r"fattur\w* elettronic|\bsdi\b|sistema di interscambio"),
    ("fondo-perduto", "Contributi a fondo perduto", r"fondo perduto"),
    ("gmt", "Imposta minima globale", r"imposta minima|global minimum|pillar|pilastro"),
    ("impatriati", "Impatriati e neo residenti", r"impatriat|rientro dei cervelli|neo ?-?resident|ricercatori e docenti"),
    ("bollo", "Imposta di bollo", r"imposta di bollo|\bbollo\b(?! auto)"),
    ("registro", "Imposta di registro", r"imposta di registro|registrazione (degli atti|del contratto)"),
    ("soggiorno", "Imposta di soggiorno", r"imposta di soggiorno|contributo di soggiorno"),
    ("ipocatastali", "Imposte ipotecaria e catastale", r"ipotecari|imposta catastale|imposte ipotecaria"),
    ("prima-casa", "Agevolazioni prima casa", r"prima casa"),
    ("imu", "IMU", r"\bimu\b|imposta municipale|\bici\b"),
    ("irap", "IRAP", r"\birap\b|imposta regionale sulle attivita produttive"),
    ("ires", "IRES e reddito d'impresa", r"\bires\b|reddito d'impresa|redditi d'impresa"),
    ("irpef", "IRPEF", r"\birpef\b|persone fisiche"),
    ("isa", "ISA e studi di settore", r"\bisa\b|indici sintetici di affidabilita|studi di settore"),
    ("isee", "ISEE e DSU", r"\bisee\b|\bdsu\b|dichiarazione sostitutiva unica|indicatore della situazione economica"),
    ("iva", "IVA: disciplina generale", r"\biva\b|valore aggiunto"),
    ("iva-edilizia", "IVA in edilizia e operazioni immobiliari", r"iva\b.{0,80}(edil|immobil|costruzion|fabbricat|ristrutturaz)|reverse charge.{0,60}edil|cessioni di fabbricati"),
    ("ivafe", "IVAFE, IVIE e monitoraggio fiscale", r"\bivafe\b|\bivie\b|monitoraggio fiscale|quadro rw|attivita (finanziarie )?detenute all'estero"),
    ("iper", "Iperammortamento, Transizione 4.0 e 5.0", r"iper ?-?ammortament|super ?-?ammortament|transizione [45]\.0|industria 4\.0|beni strumentali nuovi"),
    ("interessi-legali", "Interessi legali e di mora", r"interesse legale|interessi legali|interessi di mora|saggio (degli )?interessi"),
    ("occasionali", "Lavoro autonomo occasionale", r"occasional"),
    ("autonomo", "Lavoro autonomo e professionisti", r"lavoro autonomo|professionist|arti e professioni"),
    ("sportivo", "Lavoro sportivo e sport dilettantistico", r"sportiv|dilettantistic|\basd\b|\bssd\b"),
    ("libri", "Libri, registri e scritture contabili", r"libri (contabili|sociali)|registri (iva|contabili)|scritture contabili|tenuta della contabilita|libro giornale"),
    ("locazioni", "Locazioni", r"locazion|affitt"),
    ("locazioni-brevi", "Locazioni brevi", r"locazion[ei] brev|affitti brevi|codice identificativo nazionale"),
    ("naspi", "NASpI e DIS-COLL", r"\bnaspi\b|dis-?coll|disoccupazione"),
    ("oneri", "Oneri detraibili e deducibili", r"oneri (detraibili|deducibili)|spese sanitarie|spese (di istruzione|universitarie|funebri|veterinarie|per l'istruzione)|detrazion[ei] (per|delle) spese"),
    ("straordinarie", "Operazioni straordinarie", r"fusion[ei]|scission|conferiment|trasformazion|cessione d'azienda|cessione di azienda|affitto d'azienda"),
    ("patent-box", "Patent box", r"patent box|beni immateriali"),
    ("perdite", "Perdite fiscali e riporto", r"perdite fiscali|riporto delle perdite|perdite (pregresse|d'impresa)"),
    ("pensionati-esteri", "Pensionati esteri (regime del 7%)", r"pensionat\w* .{0,30}ester|24-ter|regime agevolato per i pensionati"),
    ("plusvalenze", "Plusvalenze e redditi diversi", r"plusvalenz|redditi diversi"),
    ("privacy", "Privacy e protezione dei dati", r"privacy|protezione dei dati personali|garante per la protezione"),
    ("rivalutazione", "Rivalutazione di beni, partecipazioni e terreni", r"rivalutazione (dei beni|delle partecipazioni|dei terreni)|rideterminazione del (costo|valore)|affrancamento"),
    ("minimi", "Regime dei minimi", r"regime dei minimi|contribuenti minimi|regime di vantaggio"),
    ("forfetario", "Regime forfetario", r"forfet|forfett"),
    ("cciaa", "Registro imprese e Camera di commercio", r"registro delle imprese|camera di commercio|\bcciaa\b|\bsari\b"),
    ("rent-to-buy", "Rent to buy", r"rent to buy|godimento in funzione della successiva alienazione"),
    ("residenza", "Residenza fiscale", r"residenza fiscale|trasferimento della residenza|\baire\b|non resident"),
    ("recupero-edilizio", "Recupero del patrimonio edilizio", r"recupero (del )?patrimonio edilizio|16-bis|ristrutturazion"),
    ("rimborsi", "Rimborsi d'imposta", r"rimbors[oi]"),
    ("riscossione", "Riscossione, cartelle e rateazioni", r"riscossion|cartell[ae]|rateazion|rateizzazion|agente della riscossione"),
    ("ritenute", "Ritenute", r"ritenut[ae]"),
    ("rottamazioni", "Rottamazioni e definizioni agevolate", r"rottamazion|definizion[ei] agevolat|saldo e stralcio|stralcio|tregua fiscale|pace fiscale"),
    ("sabatini", "Nuova Sabatini", r"sabatini"),
    ("sanzioni", "Sanzioni e ravvedimento", r"sanzion|ravvediment"),
    ("reati", "Reati tributari", r"reat[oi] tribut|74/2000|dichiarazione fraudolenta"),
    ("sismabonus", "Sismabonus", r"sismabonus|rischio sismico|misure antisismiche|antisismic"),
    ("srl", "Società a responsabilità limitata", r"\bs\.?r\.?l\b|responsabilita limitata"),
    ("spa", "Società per azioni", r"\bs\.?p\.?a\b|societa per azioni"),
    ("cooperative", "Società cooperative", r"cooperativ"),
    ("soc-persone", "Società di persone", r"societa di persone|\bs\.?n\.?c\b|\bs\.?a\.?s\b|societa semplice"),
    ("comodo", "Società di comodo", r"societa di comodo|non operativ"),
    ("startup", "Start-up e PMI innovative", r"start ?-?up|pmi innovativ"),
    ("successioni", "Successioni e donazioni", r"successi(one|oni)|donazion|eredit"),
    ("suap", "SUAP e attività produttive", r"\bsuap\b|sportello unico|segnalazione certificata di inizio attivita"),
    ("superbonus", "Superbonus", r"superbonus|110 per cento"),
    ("tari", "TARI e tributi locali minori", r"\btari\b|\btasi\b|canone unico|rifiuti"),
    ("terzo-settore", "Enti del Terzo settore e non commerciali", r"terzo settore|\bets\b|\bonlus\b|\bodv\b|\baps\b|impresa sociale|enti non commerciali|5 per mille|cinque per mille"),
    ("tfr", "TFR e previdenza complementare", r"\btfr\b|trattamento di fine rapporto|previdenza complementare|fondi pensione"),
    ("transfer-pricing", "Transfer pricing, CFC e stabile organizzazione", r"transfer pricing|prezzi di trasferimento|\bcfc\b|stabile organizzazione|exit tax|doppi[ae] imposizion"),
    ("trasparenza", "Trasparenza fiscale e consolidato", r"trasparenza fiscale|regime di trasparenza|consolidato (nazionale|fiscale)"),
    ("trust", "Trust", r"\btrust\b"),
    ("prov-autonome", "Tributi immobiliari locali (IMIS, IMI, ILIA)", r"\bimis\b|\bimi\b|\bilia\b"),
    ("vendite-domicilio", "Vendite a domicilio", r"vendit\w* a domicilio|incaricat\w* (alle|delle|della) vendit"),
    ("welfare", "Welfare aziendale e fringe benefit", r"welfare aziendale|fringe benefit|premi di risultato|benefit"),
    ("zes", "ZES e agevolazioni per il Mezzogiorno", r"\bzes\b|zona economica speciale|mezzogiorno"),
    ("incentivi-lavoro", "Incentivi all'occupazione ed esoneri contributivi", r"incentiv\w* .{0,20}(occupazione|assunzion)|esonero contributiv|decontribuzione"),
    ("interpello", "Interpello", r"istanz\w* di interpello|disciplina dell'interpello|interpell[oi] (preventiv|probatori|disapplicativ|antiabuso|ordinari|nuovi investimenti)|articolo 11 della legge (n\. )?212"),
    ("statuto", "Statuto del contribuente", r"statuto (dei diritti )?del contribuente|212/2000"),
    ("revisione", "Revisione legale e collegio sindacale", r"revisione legale|revisor[ei]|collegio sindacale|sindaci\b"),
    ("dividendi", "Dividendi e partecipazioni", r"dividend|\bpex\b|partecipazion\w* .{0,40}(cession|plusvalenz)"),
    ("fondiari", "Redditi fondiari e immobili", r"redditi fondiari|fabbricati|immobili non locati|reddito dei fabbricati"),
]
INDICE_C = [(i, n, re.compile(r)) for i, n, r in INDICE]
# Per gli argomenti specifici (espressioni che non danno falsi positivi) conta anche il testo: query FTS5.
INDICE_TESTO = {
    "bonus-verde": '"bonus verde" OR "sistemazione a verde"',
    "sabatini": 'sabatini',
    "vendite-domicilio": '"vendite a domicilio" OR "vendita a domicilio" OR "incaricati alla vendita" OR "incaricati delle vendite"',
    "rent-to-buy": '"rent to buy" OR "godimento in funzione della successiva alienazione"',
    "locazioni-brevi": '"locazioni brevi" OR "locazione breve" OR "codice identificativo nazionale"',
    "agriturismo": 'agrituris*',
    "colonnine": '"infrastrutture di ricarica" OR colonnine',
    "cripto": '"cripto attività" OR "valute virtuali" OR criptovalut*',
    "minimi": '"regime dei minimi" OR "contribuenti minimi"',
    "rivalutazione": '"rideterminazione del costo" OR "rideterminazione dei valori"',
    "gmt": '"imposta minima integrativa" OR "imposta minima nazionale" OR "global minimum tax"',
    "trust": '"trust autodichiarato" OR "trust opaco" OR "trust trasparente" OR "beni in trust"',
    "condoni-edilizi": '"condono edilizio" OR "sanatoria edilizia" OR "salva casa"',
}


def argomenti(titolo: str, oggetto: str) -> list[str]:
    h = senza_accenti(f"{titolo} {oggetto}")
    return [i for i, _, rx in INDICE_C if rx.search(h)]


# Regole di classificazione su titolo + oggetto (minuscolo, senza accenti). Un atto può avere più voci.
REGOLE = {
    "t-red-irpef": r"\birpef\b|detrazion|deduzion|erogazioni liberali|detrazion[ei] (d'imposta|per)|oneri deducibili|spese sanitarie|730|addizional[ei] (regional|comunal)|familiari a carico|redditi fondiari|locazion[ei] .*cedolare|cedolare secca|art(icolo|\.)? ?1[05]\b.*tuir",
    "t-red-ires": r"\bires\b|riporto delle perdite|perdite|162-bis|holding|\bsiiq\b|\bsicaf\b|\boicr\b|gefia|reddito d'impresa|art(icolo|\.)? ?(8[3-9]|9\d|10\d|11\d)\b.*tuir|ammortament|interessi passivi|perdite fiscali|consolidato (nazionale|fiscale)|societa di comodo|\bace\b|aiuto alla crescita|costi indeducibili|plusvalenze patrimoniali|rivalutazione dei beni",
    "t-red-dip": r"lavoro dipendente|produttivita|cuneo fiscale|lavoro notturno|straordinari|dipendent|redditi di lavoro|sostitut[oi] d'imposta|ritenut[ae]|welfare aziendale|fringe benefit|premi di risultato|\btfr\b|trattamento di fine rapporto|cu\b|certificazione unica|smart working|trasferta|stock option|incrementi retributivi|detassazione",
    "t-red-aut": r"lavoro autonomo|lezioni private|occasional|professionist|arti e professioni|compensi professional|art(icolo|\.)? ?54\b",
    "t-red-forf": r"forfetari|forfettari|regime di vantaggio|flat tax incrementale|commi da 54 a 89",
    "t-red-cap": r"redditi (diversi|di capitale)|carried interest|finanziament|fondi comuni|plusvalenz|dividend|partecipazion|cripto|crypto|polizz|titoli|obbligazion|rideterminazione del (costo|valore)|affrancamento|\bpex\b|capital gain|trust",
    "t-iva-pres": r"\biva\b|imposta sul valore aggiunto|633/1972|633/72|633 del 1972|d\.p\.r\. ?n?\.? ?633",
    "t-iva-detr": r"detrazione (dell'iva|iva)|rettifica della detrazione|pro[- ]rata|split payment|scissione dei pagamenti|reverse charge|inversione contabile|note di variazione|nota di variazione",
    "t-iva-fe": r"fattur\w* elettronic|corrispettivi telematici|\bsdi\b|sistema di interscambio|scontrino|registratori telematici|esterometro|e-fattur",
    "t-iva-int": r"intracomunitar|intrastat|direttiv[ae] .*(iva|ce)|esportazion|importazion|non resident|operazioni con l'estero|dichiarazione d'intento|lettere d'intento|plafond|territorialita|\boss\b|one stop shop|identificazione diretta",
    "t-iva-es": r"aliquot.*iva|iva .*aliquot|esenzion.*iva|iva.*esent|operazioni esenti|art(icolo|\.)? ?10\b.*633|n\. ?10\) dell'articolo 10|tabella a",
    "t-iva-dich": r"liquidazion[ei] (periodic|iva)|dichiarazione (annuale )?iva|rimbors[oi] (dell'iva|iva|del credito iva)|credito iva|lipe|acconto iva",
    "t-irap-base": r"\birap\b|imposta regionale sulle attivita produttive|446/1997",
    "t-ind-reg": r"imposta di registro|registro|ipotecari|catastal|prima casa|131/1986|atti giudiziari|locazion[ei].*registr",
    "t-ind-succ": r"successi(one|oni)|donazion|liberalita|346/1990|imposta sulle successioni",
    "t-ind-bollo": r"imposta di bollo|\bbollo\b|accis|tobin|transazioni finanziarie|ivafe|\bivie\b|imposta sui servizi digitali|\bdst\b|plastic tax|sugar tax|tassa automobilistic|imposta sulle assicurazioni|imposta sostitutiva sui finanziamenti",
    "t-loc-imu": r"\bimu\b|imposta municipale|\bici\b",
    "t-loc-altri": r"\btari\b|\btasi\b|tributi locali|imposta di soggiorno|canone unico|addizionale comunale|\bcosap\b|\btosap\b",
    "t-ris-f24": r"codic[ei] tributo|causal[ei] contribut|modello f24|\bf24\b|codice tributo|istituzione dei codici",
    "t-ris-comp": r"compensazion|credito d'imposta.*(utilizz|cessione)|cessione del credito|crediti d'imposta|visto di conformita",
    "t-ris-ris": r"riscossion|rateazion|rateizzazion|cartell[ae]|rottamazion|definizione agevolata dei carichi|agente della riscossione|ruol[oi]\b|602/1973",
    "t-cond-rott": r"rottamazion|definizion[ei] agevolat[ae] (dei carichi|delle cartelle|dei debiti|delle somme|dei ruoli)|riammissione alla definizione|carichi affidati.{0,60}definizion|193/2016|148/2017",
    "t-cond-str": r"saldo e stralcio|stralcio (dei|delle|automatico)|annullamento (automatico )?(dei|delle) (debiti|carichi|cartelle)|discarico automatico|debiti (di importo )?fino a (mille|1\.?000|5\.?000)|mini ?cartelle",
    "t-cond-fisc": r"condon[oi](?! edilizi)|289/2002|definizion[ei] agevolat[ae] (delle liti|delle controversie|degli atti|dei processi verbali|degli avvisi|delle irregolarita|delle violazioni)|pace fiscale|tregua fiscale|regolarizzazione (delle irregolarita|degli omessi)|ravvedimento speciale|dichiarazione integrativa speciale|chiusura delle liti|liti fiscali pendenti|conciliazione agevolata|rinuncia agevolata|collaborazione volontaria|voluntary disclosure|emersione",
    "t-cond-edil": r"condon[oi] ediliz|sanatoria edilizia|abusi edilizi|abusivismo|oblazione|47/1985|accertamento di conformita|salva casa|permesso di costruire in sanatoria|tolleranze costruttive",
    "t-acc-acc": r"accertament|sequestro|confisca|elusiv|evasione|controll[oi] (formal|automatizz|fiscal)|verifich|indagini finanziarie|redditometro|accertamento sintetico|600/1973|avvisi bonari|lettere di compliance|comunicazioni di anomalia",
    "t-acc-cpb": r"concordato preventivo biennale|\bcpb\b",
    "t-acc-isa": r"\bisa\b|indici sintetici di affidabilita|studi di settore",
    "t-acc-coop": r"adempimento collaborativo|cooperative compliance",
    "t-acc-adr": r"disciplina dell.interpello|istanz[ae] di interpello|accertamento con adesione|autotutela|conciliazion|218/1997|contraddittorio preventivo",
    "t-san-amm": r"sanzion[ei] amministrativ|ravvediment|471/1997|472/1997|sanzion",
    "t-san-pen": r"reat[oi] tribut|74/2000|penal|dichiarazione fraudolenta|omesso versamento.*penal",
    "t-cont-proc": r"processo tributario|controversie tributarie|contenzios|giustizia tributaria|ricorso|corte di giustizia tributaria|546/1992|sentenz|definizione agevolata delle liti|liti pendenti",
    "t-agev-edil": r"superbonus|art(icolo|\.)? ?(119|121)\b|14, comma 2-quater|63 del 2013|63/2013|recupero (del )?patrimonio edilizio|bonus edili|ecobonus|sismabonus|recupero del patrimonio edilizio|riqualificazione energetica|sconto in fattura|cessione dei crediti edilizi|bonus facciate|barriere architettoniche|16-bis|119 del decreto|bonus mobili|art(icolo|\.)? ?121",
    "t-agev-inv": r"transizione 4\.0|transizione 5\.0|industria 4\.0|ricerca e sviluppo|innovazione tecnologica|beni strumentali|iper ?ammortament|super ?ammortament|patent box|credito d'imposta (per|ricerca|investimenti)|start ?-?up innovativ|pmi innovativ|nuovi investimenti",
    "t-agev-zes": r"\bzes\b|sismic|calamit|zona economica speciale|mezzogiorno|sud|aree svantaggiat|zone franche|\bzfu\b|sisma|terremoto|eventi calamitosi|alluvion",
    "t-agev-altri": r"credito d'imposta|bonus|agevolazion|contribut[oi] a fondo perduto|esonero|esenzion",
    "t-int-res": r"residenza fiscale|residence for tax|impatriat|rientro dei cervelli|neo ?-?resident|non resident|frontalier|art(icolo|\.)? ?2\b.*tuir|trasferimento della residenza|anagrafe degli italiani residenti all'estero|\baire\b",
    "t-int-cfc": r"\bcfc\b|controlled foreign|transfer pricing|prezzi di trasferimento|stabile organizzazione|exit tax|convenzion[ei] contro le doppie imposizioni|doppia imposizione|branch exemption|credito per (le )?imposte (pagate )?all'estero|art(icolo|\.)? ?165",
    "t-int-gmt": r"imposta minima (globale|nazionale)|global minimum tax|pillar|pilastro|209/2023",
    "t-ets-ets": r"terzo settore|\bets\b|\bonlus\b|enti non commerciali|\bodv\b|\baps\b|117/2017|impresa sociale|5 per mille|cinque per mille|runts",
    "t-ets-sport": r"sport(iv)?|\bssd\b|\basd\b|dilettantistic",
    "t-gen-stat": r"statuto (dei diritti )?del contribuente|212/2000|abuso del diritto|10-bis",
    "t-gen-anag": r"codice fiscale|partita iva|anagrafe tributaria|codici ente|codice ente|attribuzione del numero",
    "t-gen-dich": r"dichiarazion[ei] dei redditi|modello (redditi|730|770|unico)|\b770\b|adempiment|comunicazion[ei]|termini di presentazione|proroga|scadenz|modell[oi] di dichiarazione|approvazione del modello|provvedimento.*modell",
    "t-gen-tu": r"testo unico",
    "c-bil-norme": r"bilancio d'esercizio|bilancio di esercizio|redazione del bilancio|principi di redazione|2423|2424|2425|2426|derivazione rafforzata|nota integrativa",
    "c-bil-cons": r"bilancio consolidato|consolidamento",
    "c-bil-ets": r"bilancio degli enti del terzo settore|rendiconto (per cassa|gestionale).*terzo",
    "c-oic-att": r"\boic\b|organismo italiano di contabilita|principi contabili nazionali",
    "c-ias-ifrs": r"\bias\b|\bifrs\b|principi contabili internazionali",
    "c-rev-rev": r"revisione legale|revisor[ei]|39/2010",
    "c-scr-libri": r"scritture contabili|libri contabili|libro giornale|tenuta (dei|della) (registri|contabilita)|conservazione (sostitutiva|elettronica|digitale)|registri iva|contabilita semplificata|contabilita ordinaria",
    "s-tipi-cap": r"\bs\.?r\.?l\b|\bs\.?p\.?a\b|societa di capitali|societa a responsabilita limitata|societa per azioni|codice civile|262/1942",
    "s-tipi-pers": r"societa di persone|\bs\.?n\.?c\b|\bs\.?a\.?s\b|societa semplice|impresa familiare|associazion[ei] professional|art(icolo|\.)? ?5\b.*tuir",
    "s-ctrl-coll": r"collegio sindacale|sindaci\b|organo di controllo|amministratori|assemblea",
    "s-reg-tit": r"registro delle imprese|titolare effettivo|titolarita effettiva|camera di commercio",
    "s-reg-suap": r"\bsuap\b|sportello unico (per le )?attivita produttive|\bscia\b|segnalazione certificata di inizio attivita|160/2010|impresainungiorno|fascicolo d.impresa",
    "s-str-fus": r"fusion|scission|conferiment|scambio di partecipazioni|operazioni straordinarie|cessione d'azienda|cessione di azienda|affitto d'azienda|riorganizzazion",
    "s-str-liq": r"trasformazion|liquidazion[ei] (della societa|volontaria)|scioglimento|estinzione della societa|cancellazione",
    "s-cri-neg": r"crisi d'impresa|crisi di impresa|insolvenz|concordato preventivo(?! biennale)|accordi? di ristrutturazione|composizione negoziata|fallimento|liquidazione giudiziale|14/2019|transazione fiscale",
    "s-cri-fisc": r"transazione fiscale|crediti tributari.*(concordat|crisi)|trattamento dei crediti tributari",
    "s-cri-sovr": r"sovraindebitamento|esdebitazione",
    "t-prev-contr": r"contribut[oi] (previdenzial|assistenzial|obbligatori|dovut)|aliquot[ae] contributiv|gestione separata|gestione (artigiani|commercianti)|\bivs\b|minimale|massimale contributiv|uniemens|\bdurc\b|riscossione dei contributi|piano dei conti|contribuzione",
    "t-prev-prest": r"pension|\bnaspi\b|dis-coll|cassa integrazione|\bcig[os]?\b|ammortizzator|assegno (unico|di inclusione|sociale)|indennit|maternit|paternit|congedo|malattia|invalidit|\bisee\b|reddito di cittadinanza|supporto per la formazione|ape sociale|quattordicesima|prestazion",
    "t-prev-naspi": r"\bnaspi\b|nuova prestazione di assicurazione sociale|dis-?coll|indennita di disoccupazione|disoccupazione involontaria",
    "t-prev-fam": r"assegno unico|\bauu\b|assegn[oi] (per il |al )?nucleo familiare|\banf\b|assegni familiari|assegno temporaneo",
    "f-caf-730": r"\b730\b|assistenza fiscale|dichiarazione precompilata|precompilat|\bcaf\b|centri di assistenza fiscale",
    "f-caf-isee": r"\bisee\b|\bdsu\b|dichiarazione sostitutiva unica|indicatore della situazione economica|159/2013",
    "f-caf-imu": r"\bimu\b|imposta municipale propria",
    "f-caf-red": r"\bred\b|dichiarazion[ei] reddituali|verific[ah]e? reddituali?|campagna red|\binvciv\b|\bicric\b|\biclav\b|\baccas\b|dichiarazioni di responsabilita",
    "f-caf-succ": r"\bsuccession[ei]\b(?! (nel|nei|nella|nelle|del|dei|della|delle|di leggi|a titolo particolare|universale))|346/1990|\beredi\b|eredita|asse ereditario|de cuius",
    "t-prev-lav": r"esonero contributiv|incentiv[oi] (all'|per l')?(occupazione|assunzion)|decontribuzione|assunzion|apprendist|lavoro (domestico|agricolo|intermittente|occasionale|sportivo)|libretto famiglia|contratto di prestazione occasionale|somministrazione|tirocin|rapporto di lavoro",
}
REGOLE_C = {k: re.compile(v) for k, v in REGOLE.items()}

# Norme principali: voce fissa per titolo/oggetto
NORME_FISSE = [
    # area CAF e prestazioni INPS (prima delle voci generiche: vale la prima corrispondenza)
    (r"159/2013|2013, n\. 159\b", ["f-caf-isee"]),
    (r"230/2021|2021, n\. 230\b", ["t-prev-fam"]), (r"69/1988|1988, n\. 69\b", ["t-prev-fam"]),
    (r"22/2015|2015, n\. 22\b", ["t-prev-naspi"]),
    (r"346/1990|1990, n\. 346\b", ["f-caf-succ", "t-ind-succ"]),
    (r"504/1992|1992, n\. 504\b", ["f-caf-imu", "t-loc-imu"]),
    (r"2019, n\. 160\b", ["f-caf-imu", "t-loc-imu", "t-gen-altro"]),
    (r"2014, n\. 175\b|1999, n\. 164\b", ["f-caf-730"]),
    (r"1991, n\. 412\b", ["f-caf-red"]),
    (r"160/2010|2010, n\. 160\b", ["s-reg-suap"]),
    # riscossione, definizioni agevolate e condoni
    (r"193/2016|2016, n\. 193\b|148/2017|2017, n\. 148\b|38/2026|2026, n\. 38\b", ["t-cond-rott", "t-ris-ris"]),
    (r"119/2018|2018, n\. 119\b", ["t-cond-rott", "t-cond-str", "t-cond-fisc"]),
    (r"41/2021|2021, n\. 41\b", ["t-cond-str"]), (r"51/2023|2023, n\. 51\b", ["t-cond-rott", "t-cond-fisc"]),
    (r"2022, n\. 197\b", ["t-cond-rott", "t-cond-str", "t-cond-fisc", "t-gen-altro"]),
    (r"2018, n\. 145\b", ["t-cond-str", "t-gen-altro"]), (r"2025, n\. 199\b", ["t-cond-rott", "t-gen-altro"]),
    (r"289/2002|2002, n\. 289\b|1991, n\. 413\b", ["t-cond-fisc", "t-gen-altro"]),
    (r"47/1985|1985, n\. 47\b|269/2003|2003, n\. 269\b|69/2024|2024, n\. 69\b|2001, n\. 380\b|1994, n\. 724\b",
     ["t-cond-edil"]),
    (r"2024, n\. 110\b|2025, n\. 33\b|1999, n\. 112\b|1999, n\. 46\b", ["t-ris-ris"]),
    (r"917/1986|imposte sui redditi", ["t-red-irpef", "t-red-ires", "t-gen-tu"]),
    (r"633/1972|valore aggiunto", ["t-iva-pres"]),
    (r"600/1973|accertamento", ["t-acc-acc"]), (r"602/1973|riscossione", ["t-ris-ris"]),
    (r"131/1986|imposta di registro", ["t-ind-reg"]), (r"212/2000|statuto", ["t-gen-stat"]),
    (r"471/1997|472/1997|sanzioni", ["t-san-amm"]), (r"74/2000|reati", ["t-san-pen"]),
    (r"546/1992|processo tributario|giustizia tributaria", ["t-cont-proc"]), (r"241/1997|versamenti", ["t-ris-comp"]),
    (r"446/1997|irap", ["t-irap-base"]), (r"190/2014", ["t-red-forf"]), (r"218/1997", ["t-acc-adr"]),
    (r"14/2019|crisi d'impresa", ["s-cri-neg"]), (r"codice civile", ["s-tipi-cap", "c-bil-norme"]),
    (r"legge (finanziaria|di bilancio)|bilancio di previsione dello stato|formazione del bilancio", ["t-gen-altro"]),
]

FISCALE_NORMA = re.compile(r"impost|tribut|fiscal|iva\b|valore aggiunto|redditi|accertament|riscossion|sanzion|registro|"
                           r"bilancio|societ|crisi|contabil|revision|finanziaria|tuir|dogan|accis|bollo|successio|catast")

# norme che citano nel testo le leggi tributarie principali: entrano nella pagina anche se il titolo
# non è fiscale (leggi di settore, decreti sisma, regolamenti con articoli fiscali)
CITA_FISCALI = ['"1986 n 917"', '"testo unico delle imposte sui redditi"', '"1972 n 633"', '"1973 n 600"',
                '"1973 n 602"', '"1997 n 471"', '"1997 n 472"', '"1992 n 546"', '"1997 n 241"', '"1997 n 446"',
                '"2000 n 212"', '"1986 n 131"', '"1990 n 346"', '"1972 n 642"', '"1998 n 322"', '"2023 n 111"']


def norme_citanti(db) -> set[int]:
    ids: set[int] = set()
    for q in CITA_FISCALI:
        ids.update(int(d) for (d,) in db.execute("SELECT doc_id FROM frammenti WHERE frammenti MATCH ?", (q,)))
    return ids


def senza_accenti(s: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", s or "") if unicodedata.category(c) != "Mn").lower()


def classifica(tipo: str, titolo: str, oggetto: str) -> list[str]:
    h = senza_accenti(f"{titolo} {oggetto}")
    voci = []
    if tipo in ("norma", "gu-norma", "gu-testo-coordinato"):
        for pat, ids in NORME_FISSE:
            if re.search(pat, h):
                voci += ids
                break
        if "testo unico" in h and "t-gen-tu" not in voci:
            voci.append("t-gen-tu")
    if tipo == "delibere-comunali":
        return ["t-loc-del"]
    if tipo == "ateco":
        return ["s-reg-ateco"]
    inps = tipo.startswith("inps")
    gu_amm = tipo.startswith("gu-") and tipo not in ("gu-norma", "gu-testo-coordinato")
    for k, rx in REGOLE_C.items():
        if k.startswith("t-prev") and not (inps or gu_amm or tipo == "news"):
            continue  # le voci previdenziali valgono solo per gli atti INPS (e per le notizie)
        if rx.search(h) and k not in voci:
            voci.append(k)
    if tipo.startswith("ader-"):
        cond = [v for v in voci if v.startswith("t-cond")]
        return (cond or ["t-ris-ris"]) + [v for v in voci if v.startswith("t-ris") and v != "t-ris-ris"][:1] + \
            (["t-ris-ris"] if cond else [])
    if tipo == "suap-scheda":
        return ["s-reg-suap"] + [v for v in voci if v.startswith("s-") and v != "s-reg-suap"][:3]
    if tipo == "sari-scheda":
        voci = ["s-reg-sari"] + [v for v in voci if v.startswith("s-") and v != "s-reg-sari"][:3]
        return voci
    if inps:
        if not any(v.startswith("t-prev") for v in voci):
            voci.insert(0, "t-prev-contr" if "contribut" in h else "t-prev-prest")
        prev = [v for v in voci if v.startswith("t-prev")]
        if len(prev) > 1 and "t-prev-prest" in prev and {"t-prev-naspi", "t-prev-fam"} & set(prev):
            prev.remove("t-prev-prest")  # c'è già la voce specifica
        caf = [v for v in voci if v.startswith("f-caf")]
        voci = prev + caf + [v for v in voci if not v.startswith(("t-prev", "f-caf"))][:2]
        return voci[:6]
    # voci generiche solo se non c'è altro di più specifico
    if "t-agev-altri" in voci and any(v.startswith("t-agev-") and v != "t-agev-altri" for v in voci):
        voci.remove("t-agev-altri")
    if "t-san-amm" in voci and len(voci) > 2 and not re.search(r"sanzion[ei] amministrativ|ravvediment|471|472", h):
        voci.remove("t-san-amm")
    if "t-iva-pres" in voci and any(v.startswith("t-iva-") and v != "t-iva-pres" for v in voci):
        voci.remove("t-iva-pres")
    if "t-gen-dich" in voci and len(voci) > 3:
        voci.remove("t-gen-dich")
    if not voci and tipo.startswith("mef"):
        voci = ["t-loc-altri"]
    if not voci and tipo not in ("norma", "gu-norma", "gu-testo-coordinato"):
        voci = ["t-gen-altro"]
    return voci[:6]


TIPO_LABEL = {"corte-cost-sentenza": "Sentenza Corte cost.", "corte-cost-ordinanza": "Ordinanza Corte cost.",
              "corte-cost-pronuncia": "Pronuncia Corte cost.", "circolare": "Circolare", "risoluzione": "Risoluzione", "risposta-interpello": "Risposta a interpello",
              "principio-di-diritto": "Principio di diritto", "consulenza-giuridica": "Consulenza giuridica",
              "provvedimento": "Provvedimento",
              "inps-circolare": "Circolare INPS", "inps-messaggio": "Messaggio INPS", "inps-delibera": "Delibera INPS",
              "mef-circolare": "Circolare DF", "mef-risoluzione": "Risoluzione DF", "mef-comunicato": "Comunicato DF",
              "mef-faq": "FAQ DF", "mef-linee-guida": "Linee guida DF", "mef-nota": "Nota DF", "mef-decreto": "Decreto MEF",
              "mef-regolamento": "Regolamento tipo DF", "mef-documento": "Documento DF",
              "delibere-comunali": "Delibere comunali", "sari-scheda": "Scheda SARI", "ateco": "ATECO 2025",
              "scheda-ade": "Scheda AdE", "cndcec-documento": "Documento CNDCEC",
              "suap-scheda": "Pagina SUAP", "ader-pagina": "Pagina AdER", "ader-documento": "Documento AdER",
              "gu-norma": "Atto normativo (GU)", "gu-testo-coordinato": "Testo coordinato",
              "gu-decreto": "Decreto (GU)", "gu-provvedimento": "Provvedimento (GU)", "gu-comunicato": "Comunicato (GU)",
              "gu-delibera": "Delibera (GU)", "gu-circolare": "Circolare (GU)", "gu-ordinanza": "Ordinanza (GU)",
              "gu-atto": "Atto (GU)", "min-decreto": "Decreto ministeriale",
              "anac-linee-guida": "Linee guida ANAC", "anac-regolamento": "Regolamento ANAC",
              "anac-orientamento": "Orientamento ANAC", "anac-bando-tipo": "Bando tipo ANAC",
              "anac-comunicato": "Comunicato del Presidente ANAC", "anac-determinazione": "Determinazione ANAC",
              "anac-parere": "Parere ANAC", "anac-atto-presidente": "Atto del Presidente ANAC", "anac-delibera": "Delibera ANAC",
              "inail-circolare": "Circolare INAIL", "inail-istruzione-operativa": "Istruzione operativa INAIL",
              "lavoro-circolare": "Circolare Min. Lavoro", "lavoro-circolare-congiunta": "Circolare congiunta Min. Lavoro",
              "lavoro-lettera-circolare": "Lettera circolare Min. Lavoro", "lavoro-nota": "Nota Min. Lavoro",
              "lavoro-decreto-ministeriale": "Decreto ministeriale (Lavoro)",
              "lavoro-decreto-interministeriale": "Decreto interministeriale (Lavoro)",
              "lavoro-direttiva": "Direttiva Min. Lavoro", "lavoro-interpello": "Interpello Min. Lavoro",
              "adm-circolare": "Circolare ADM", "adm-determinazione": "Determinazione ADM", "adm-risoluzione": "Risoluzione ADM",
              "modello-istruzioni": "Istruzioni modello dichiarativo",
              "dottrina-fiscale": "Dottrina EC News (fiscale)", "dottrina-lavoro": "Dottrina EC News (lavoro)",
              "documento-studio": "Documento dello studio"}
SCHEDE_OP = ("scheda-ade", "cndcec-documento", "sari-scheda", "suap-scheda", "ader-pagina", "ader-documento")  # sezione "Schede operative"

# fonte del documento (campo `fonte` del database) -> id della fonte nella pagina
def fonte_id(tipo: str, fonte: str) -> str:
    if tipo == "documento-studio":
        return "studio"
    if tipo == "norma":
        return "normattiva"
    if tipo.startswith("gu-"):
        return "gu"
    if tipo == "min-decreto":
        return "ministeri"
    if tipo.startswith("inps"):
        return "inps"
    if tipo == "delibere-comunali":
        return "mef-delibere"
    if tipo.startswith("mef"):
        return "mef"
    if tipo == "sari-scheda":
        return "sari"
    if tipo == "scheda-ade":
        return "ade-schede"
    if tipo == "cndcec-documento":
        return "cndcec"
    if tipo == "suap-scheda":
        return "suap"
    if tipo.startswith("ader-"):
        return "ader"
    if tipo == "ateco":
        return "ateco"
    if tipo.startswith("corte-cost"):
        return "cortecost"
    for pre, fid in (("anac-", "anac"), ("inail-", "inail"), ("lavoro-", "lavoro"), ("adm-", "adm"),
                     ("modello-", "ade-modelli"), ("dottrina-", "ecnews")):
        if tipo.startswith(pre):
            return fid
    return "ade"


def voce_studio(aid: str, titolo: str, data: str) -> dict:
    """Documento caricato dallo studio dal sito (scripts/documenti_studio.py): materiale interno, né norma né prassi."""
    return {"id": aid, "cat": "Documenti dello studio", "fonte": "studio", "tipo": TIPO_LABEL["documento-studio"],
            "num": "", "data": data or "", "titolo": (titolo or "").strip(), "sintesi": "", "rif": "", "url": ""}


def estremi_prassi(tipo: str, titolo: str):
    num = ""
    if tipo in ("delibere-comunali", "sari-scheda", "ateco", "scheda-ade", "cndcec-documento", "suap-scheda",
                "ader-pagina", "ader-documento"):
        m = re.search(r"^SARI (\S+)", titolo) or re.search(r"Divisione (\d+)", titolo)
        return TIPO_LABEL.get(tipo, tipo), (m.group(1) if m else "")
    m = re.search(r"n\.?\s*([\d]+(?:\s*/\s*(?:E|DF))?)", titolo, re.I)
    if m:
        num = m.group(1).replace(" ", "")
    return TIPO_LABEL.get(tipo, tipo.title()), num


# La pagina pubblica resta sul perimetro di prima (limite di 256 MiB per la pubblicazione):
# le fonti aggiunte il 07/12/2026 (normativa vigente completa, INPS completo, ANAC, INAIL, Lavoro, ADM,
# istruzioni dei modelli) vanno solo nell'archivio su Drive per la chat.
_PAGINA_CONSIGLIATE = {"Testi Unici", "Leggi finanziarie e di bilancio", "Codici"}
_PAGINA_FISCALI = {"Decreti Legislativi", "DL e leggi di conversione", "DL proroghe",
                   "Leggi delega e relativi provvedimenti delegati", "Regolamenti governativi", "Regolamenti ministeriali"}


def nella_pagina(tipo: str, oggetto: str, fonte: str) -> bool:
    import bdf
    if tipo.startswith(("anac-", "inail-", "lavoro-", "adm-", "modello-", "dottrina-")):
        return False
    # INPS: tutta la prassi, senza filtro per gestione (scelta dell'utente del 09/12/2026)
    if tipo == "norma":
        f = fonte or ""
        if f == "Normattiva":
            return True
        coll = f.replace("Normattiva - ", "", 1)
        if coll in _PAGINA_CONSIGLIATE:
            return True
        return coll in _PAGINA_FISCALI and bool(bdf.FILTRO_FISCALE.search(oggetto or ""))
    return True


def tipo_norma(titolo: str):
    t = titolo.lower()
    for k, v in [("decreto legislativo", "D.Lgs."), ("decreto del presidente della repubblica", "D.P.R."),
                 ("decreto del presidente del consiglio dei ministri", "D.P.C.M."),
                 ("decreto-legge", "D.L."), ("decreto legge", "D.L."), ("legge costituzionale", "L. cost."),
                 ("regio decreto", "R.D."), ("legge", "L."), ("decreto", "Decreto")]:
        if t.startswith(k):
            return v
    return "Atto normativo"


def esporta_notizie(db, arch: Path, giorni: int) -> int:
    """Notizie di stampa in un file a parte (archivio/notizie.json.gz.txt): si aggiorna ogni giorno
    senza rigenerare l'archivio degli atti. Solo titolo, sintesi della testata e link."""
    import base64, gzip
    from datetime import date, timedelta
    da = (date.today() - timedelta(days=giorni)).isoformat()
    notizie = []
    for did, titolo, oggetto, data, url, fonte, note in db.execute(
            "SELECT id,titolo,oggetto,data,url,fonte,note FROM documenti WHERE tipo='news' AND data>=? "
            "ORDER BY data DESC, id DESC", (da,)):
        m = re.search(r"sezione ([^.]+)\.", note or "")
        materie = [v for v in classifica("news", titolo or "", oggetto or "") if v != "t-gen-altro"]
        notizie.append({"id": f"n{did}", "data": data or "", "testata": fonte or "", "sezione": m.group(1) if m else "",
                        "titolo": (titolo or "").strip(), "sintesi": (oggetto or "").strip(),
                        "url": url if (url or "").startswith("https://") else "", "materie": materie})
    dati = json.dumps({"aggiornato": datetime.now().strftime("%d/%m/%Y %H:%M"), "giorni": giorni, "notizie": notizie},
                      ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    arch.mkdir(parents=True, exist_ok=True)
    (arch / "notizie.json.gz.txt").write_bytes(base64.b64encode(gzip.compress(dati, compresslevel=9, mtime=0)))
    return len(notizie)


SIGLE_URN = {"legge": "L.", "decreto.legislativo": "D.Lgs.", "decreto.legge": "D.L.",
             "decreto.del.presidente.della.repubblica": "D.P.R.",
             "decreto.del.presidente.del.consiglio.dei.ministri": "D.P.C.M."}


def esporta_vigenza(base: Path, arch: Path) -> None:
    """Date di vigenza per articolo (comando vigenza-articoli) in archivio/vigenza.json, per il controllo
    delle fonti della chat: {aggiornato, fonte, atti: {urn: {nome, art: {num: [inizio, fine, commi]}}}}."""
    src = base / "vigenza_articoli.json"
    if not src.exists():
        return
    import re
    v = json.loads(src.read_text(encoding="utf-8"))
    atti = {}
    for urn, a in v.get("atti", {}).items():
        m = re.search(r":([\w.]+):(\d{4})-\d\d-\d\d;(\d+)", urn)
        etich = str(a.get("nome", "")).split(" - ")[0].strip()
        sigla = f"{SIGLE_URN.get(m.group(1), m.group(1))} {m.group(3)}/{m.group(2)}" if m else ""
        nome = f"{etich} ({sigla})" if etich and sigla and etich != sigla else (sigla or etich or urn)
        atti[urn] = {"nome": nome, "art": a.get("art", {})}
    agg = v.get("aggiornato", "")
    (arch / "vigenza.json").write_text(json.dumps({"aggiornato": agg, "fonte": v.get("fonte", ""), "atti": atti},
                                                  ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Date di vigenza di {sum(len(a['art']) for a in atti.values())} articoli di {len(atti)} norme "
          f"in {arch / 'vigenza.json'}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=os.environ.get("BANCA_DATI_FISCALE") or str(Path.home() / "Documents" / "BancaDatiFiscale"))
    ap.add_argument("--out", default=None)
    ap.add_argument("--blocco-mb", type=float, default=2.5, help="dimensione indicativa di ogni file di testo")
    ap.add_argument("--giorni-notizie", type=int, default=60, help="notizie degli ultimi N giorni nella pagina")
    ap.add_argument("--solo-notizie", action="store_true",
                    help="rigenera solo archivio/notizie.json.gz.txt (aggiornamento quotidiano)")
    a = ap.parse_args()
    base = Path(a.dir)
    out = Path(a.out) if a.out else base / "pagina"
    arch = out / "archivio"
    db = sqlite3.connect(f"file:{base / 'indice.sqlite'}?mode=ro", uri=True, timeout=60)
    n_news = esporta_notizie(db, arch, a.giorni_notizie)
    print(f"{n_news} notizie degli ultimi {a.giorni_notizie} giorni in {arch / 'notizie.json.gz.txt'}")
    if a.solo_notizie:
        return
    if (arch / "testi").exists():
        shutil.rmtree(arch / "testi")
    (arch / "testi").mkdir(parents=True, exist_ok=True)

    citanti = norme_citanti(db)
    righe = [r for r in db.execute("SELECT id,tipo,titolo,oggetto,data,url,fonte,note FROM documenti WHERE tipo!='news' "
                                   "ORDER BY data DESC, id DESC").fetchall()
             if nella_pagina(r[1], r[3], r[6]) or (r[1] == "norma" and r[0] in citanti)]
    ammessi = {r[0] for r in righe}
    # una sola lettura di tutti i frammenti (doc_id non è indicizzato nella tabella FTS)
    testi: dict[int, list] = {}
    for did, pos, t in db.execute("SELECT doc_id, posizione, testo FROM frammenti ORDER BY rowid"):
        if int(did) in ammessi:
            testi.setdefault(int(did), []).append((pos, t))
    # schede operative: link alle sottopagine delle schede AdE e PDF dei documenti CNDCEC
    sez_ade: dict[str, list] = {}
    allegati: dict[str, list] = {}
    tabelle = {n for (n,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "schede_sezioni" in tabelle:
        for du, t2, u2 in db.execute("SELECT doc_url, titolo, url FROM schede_sezioni ORDER BY doc_url, ordine"):
            sez_ade.setdefault(du, []).append((t2, u2))
    if "schede_link" in tabelle:
        for du, e, l in db.execute("SELECT doc_url, etichetta, url FROM schede_link"):
            allegati.setdefault(du, []).append((e, l))
    # stato di vigenza (comando "vigenza"): abrogazioni, decadenze, abrogazioni programmate
    vig: dict[int, tuple] = {}
    if "vigenza" in tabelle:
        for row in db.execute("SELECT doc_id, stato, abrogato_da, dettaglio, conversione, verificato FROM vigenza"):
            vig[row[0]] = row[1:]
    # argomenti ristretti attribuiti anche per testo: atti che ne parlano nel corpo e non nel titolo
    ix_testo: dict[int, set] = {}
    for i, q in INDICE_TESTO.items():
        for (did,) in db.execute("SELECT DISTINCT doc_id FROM frammenti WHERE frammenti MATCH ?", (q,)):
            ix_testo.setdefault(int(did), set()).add(i)
    atti, blocco, dim, k, n_blocchi = [], {}, 0, 0, 0
    limite = a.blocco_mb * 1e6

    def chiudi():
        nonlocal blocco, dim, k
        if blocco:
            (arch / "testi" / f"{k:03d}.json").write_text(json.dumps(blocco, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            k += 1
        blocco, dim = {}, 0

    for (did, tipo, titolo, oggetto, data, url, fonte, note) in righe:
        aid = f"d{did}"
        if tipo == "norma":
            tn = tipo_norma(titolo or "")
            rec = {"id": aid, "cat": "Normativa", "fonte": "normattiva",
                   "tipo": tn if tn != "Atto normativo" else tipo_norma(oggetto or ""),
                   "num": (re.search(r"n\. ?(\d+)", titolo or "") or re.search(r"n\. ?(\d+)", oggetto or "") or [None, ""])[1],
                   "data": data or "", "titolo": (oggetto or titolo or "").strip().rstrip("."),
                   "sintesi": titolo if oggetto and titolo != oggetto else "",
                   "rif": note or "", "url": url or "",
                   # collezione di Normattiva da cui viene l'atto (le norme fondamentali scaricate una per una: "")
                   "coll": (fonte or "").replace("Normattiva - ", "", 1) if (fonte or "").startswith("Normattiva - ") else ""}
        elif tipo.startswith("gu-") or tipo == "min-decreto":
            # Gazzetta Ufficiale: testo originario come pubblicato (titolo = estremi, oggetto = rubrica dell'atto).
            # min-decreto: decreti pubblicati solo sul sito del ministero, stessa forma
            testa = re.sub(r" - .*$", "", titolo or "")
            rec = {"id": aid, "cat": "Normativa", "fonte": "gu" if tipo != "min-decreto" else "ministeri",
                   "tipo": (tipo_norma(testa) if tipo == "gu-norma" else TIPO_LABEL.get(tipo, "Atto (GU)")),
                   "num": (re.search(r"n\. ?(\d+)", testa) or [None, ""])[1],
                   "data": data or "", "titolo": (oggetto or titolo or "").strip().rstrip("."),
                   "sintesi": (titolo or "").strip(), "rif": note or "", "url": url or ""}
        elif tipo == "documento-studio":
            rec = voce_studio(aid, titolo, data)
        else:
            t, num = estremi_prassi(tipo, titolo or "")
            fid = fonte_id(tipo, fonte or "")
            u = url or ""
            if tipo == "delibere-comunali":
                u = note or ""  # pagina ufficiale MEF del comune
            elif not u.startswith("https://"):
                u = ""
            titolo_vis = (oggetto or titolo or "").strip()
            sintesi = ""
            if tipo in ("delibere-comunali", "ateco") or tipo in SCHEDE_OP or tipo.startswith("mef"):
                titolo_vis, sintesi = (titolo or "").strip(), (oggetto or "").strip()
            rec = {"id": aid, "cat": "Prassi", "fonte": fid, "tipo": t, "num": num,
                   "data": "" if tipo in ("delibere-comunali", "ateco") else (data or ""),
                   "titolo": titolo_vis, "sintesi": sintesi, "rif": "", "url": u}
            if tipo == "delibere-comunali":
                rec["cat"], rec["_loc"] = "Atti locali", 1
            if tipo == "ateco":
                rec["cat"] = "Guide operative"
            if tipo.startswith("corte-cost"):
                rec["cat"], rec["rif"] = "Giurisprudenza", (note or "").split(" · ")[0]
            if tipo in SCHEDE_OP:
                rec["cat"] = "Schede operative"
                if tipo == "scheda-ade":
                    rec["sintesi"] = re.sub(r"^Agenzia delle Entrate · ", "", sintesi)
                    rec["sez"] = [[t2, u2] for t2, u2 in sez_ade.get(url, [])]
                elif tipo.startswith("ader-"):
                    rec["sintesi"] = re.sub(r"^Agenzia Entrate-Riscossione · ", "", sintesi)
                    rec["all"] = [[e, l] for e, l in allegati.get(url, []) if l.startswith("https://")][:20]
                elif tipo == "suap-scheda":
                    rec["sintesi"] = re.sub(r"^Impresainungiorno · ", "", sintesi)
                    rec["all"] = [[e, l] for e, l in allegati.get(url, []) if l.startswith("https://")][:20]
                elif tipo == "cndcec-documento":
                    rec["all"] = [[re.sub(r"^(vai alla pagina|scarica( il)?( file)?)\s*:?\s*", "", e, flags=re.I) or e, l]
                                  for e, l in allegati.get(url, []) if l.startswith("https://")]
        if did in vig and vig[did][0] not in ("vigente",):
            st, da, dett, conv, quando = vig[did]
            da = re.sub(r"\b(Gennaio|Febbraio|Marzo|Aprile|Maggio|Giugno|Luglio|Agosto|Settembre|Ottobre|Novembre|Dicembre"
                        r"|Con|Come|Dal|Dalla|Modificazioni|Modificato|Convertito)\b",
                        lambda m: m.group(1).lower(), (da or "").title()).replace("N. ", "n. ").replace("N.", "n. ")
            rec["vig"] = [st, re.sub(r"\s+", " ", da).replace(" ,", ","), dett or "", conv or "", quando or ""]
        rec["materie"] = classifica(tipo, titolo or "", oggetto or "")
        if tipo not in ("delibere-comunali", "ateco"):
            ix = argomenti(titolo or "", oggetto or "")
            ix += [i for i in sorted(ix_testo.get(did, ())) if i not in ix]
            if ix:
                rec["idx"] = ix
        if tipo == "norma" and did not in citanti and not rec["materie"] and not rec.get("idx") and not FISCALE_NORMA.search(senza_accenti(rec["titolo"])):
            rec["_alt"] = 1  # atto non fiscale: nascosto di default
        sez = testi.get(did, [])
        if sez:
            s = [[str(p or ""), re.sub(r"[ \t]+", " ", t or "").strip()] for p, t in sez]
            peso = sum(len(x[1]) for x in s)
            if dim and dim + peso > limite:
                chiudi()
            blocco[aid] = s
            dim += peso
            rec["t"], rec["k"] = len(s), k
        atti.append(rec)
    chiudi()

    (arch / "atti.json").write_text("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in atti) + "\n]", encoding="utf-8")
    cop = {}
    for (did, tipo, titolo, oggetto, data, url, fonte, note) in righe:
        anno = int(data[:4]) if data and data[:4].isdigit() else None
        n, amin, amax = cop.get(tipo, (0, None, None))
        cop[tipo] = (n + 1, min(x for x in (amin, anno) if x) if (amin or anno) else None,
                     max(x for x in (amax, anno) if x) if (amax or anno) else None)
    def cop_di(pred):
        return "; ".join(f"{TIPO_LABEL.get(t, t)} {v[1]}-{v[2]} ({v[0]})" for t, v in sorted(cop.items()) if pred(t))
    prassi_cop = cop_di(lambda t: fonte_id(t, "") == "ade")
    n_di = lambda pred: sum(v[0] for t, v in cop.items() if pred(t))  # noqa: E731
    oggi = datetime.now().strftime("%d/%m/%Y")
    base_json = {
        "aggiornato": oggi,
        "materie": [dict(id=i, nome=n, macro=m, **({"parent": p} if p else {}), ord=o)
                    for o, (i, n, m, p) in enumerate(MATERIE)],
        "indice": [{"id": i, "nome": n} for i, n, _ in sorted(INDICE, key=lambda x: senza_accenti(x[1]))],
        "fonti": [
            {"id": "ade", "nome": "Agenzia delle Entrate", "cat": "Prassi",
             "url": "https://www.agenziaentrate.gov.it/portale/normativa-e-prassi",
             "copertura": prassi_cop + ". Testo completo dei PDF.", "ord": 1},
            {"id": "normattiva", "nome": "Normattiva", "cat": "Normativa", "url": "https://www.normattiva.it/",
             "copertura": f"{cop.get('norma', (0,))[0]} atti in testo vigente: 15 leggi tributarie fondamentali e le collezioni "
                          "Testi Unici, Leggi finanziarie e di bilancio, Codici, più gli atti di materia fiscale, "
                          "previdenziale e societaria delle raccolte Decreti legislativi, DL e leggi di conversione, "
                          "DL proroghe, Leggi delega e decreti delegati, Regolamenti governativi e ministeriali, "
                          "e le altre norme che nel testo citano le leggi tributarie principali "
                          "(Open Data, CC BY 4.0).", "ord": 2},
        ],
    }
    extra = [
        ("gu", "Gazzetta Ufficiale – Serie Generale", "Normativa", "https://www.gazzettaufficiale.it/",
         lambda t: t.startswith("gu-"),
         "Fonte RSS: ogni giorno gli atti fiscali, previdenziali e d'impresa dell'ultimo fascicolo arrivano nella "
         "sezione Notizie (estremi, oggetto e link all'atto). In archivio c'è inoltre il testo originario, come "
         "pubblicato, di una parte degli atti 2024-2026 (leggi, DL, D.Lgs., testi coordinati, decreti ministeriali, "
         "provvedimenti e comunicati). Per il testo vigente vale Normattiva"),
        ("ministeri", "Siti dei ministeri", "Normativa", "https://www.mit.gov.it/normativa",
         lambda t: t == "min-decreto",
         "Decreti attuativi richiamati dalle norme vigenti ma non pubblicati per intero in Gazzetta Ufficiale, "
         "presi dal sito del ministero che li ha emanati (es. DM 58/2017 sul sismabonus, testo coordinato MIT). "
         "Verifica sul sito del ministero eventuali modifiche successive"),
        ("inps", "INPS", "Prassi", "https://www.inps.it/it/it/inps-comunica/atti/circolari-messaggi-e-normativa.html",
         lambda t: t.startswith("inps"),
         "Circolari, messaggi, note operative e delibere di tutte le gestioni, dal 2010. "
         "Testo integrale dal portale INPS."),
        ("mef", "MEF – Dipartimento delle Finanze", "Prassi",
         "https://www.finanze.gov.it/it/fiscalita/fiscalita-regionale-e-locale/",
         lambda t: t.startswith("mef"), "Circolari e risoluzioni DF e prassi sui tributi regionali e locali, testo dei PDF."),
        ("mef-delibere", "Delibere comunali (Portale del federalismo fiscale)", "Atti locali",
         "https://www.finanze.gov.it/it/fiscalita/fiscalita-regionale-e-locale/Imposta-municipale-propria-IMU/Regolamenti-e-aliquote-ricerca/",
         lambda t: t == "delibere-comunali",
         "Una scheda per comune: estremi delle delibere IMU, TARI e altri tributi e aliquote dell'addizionale comunale IRPEF, "
         "dagli elenchi MEF. I testi delle delibere si aprono sul sito MEF."),
        ("ade-schede", "Agenzia delle Entrate – Schede informative", "Schede operative",
         "https://www.agenziaentrate.gov.it/portale/schede/pagamenti", lambda t: t == "scheda-ade",
         "Schede su adempimenti, dichiarazioni, pagamenti, rimborsi, istanze e comunicazioni: testo di tutte le "
         "sottopagine (che cos'è, chi, come, scadenze, normativa e prassi), con la data di ultimo aggiornamento."),
        ("cndcec", "CNDCEC – Documenti di studio operativi", "Schede operative", "https://commercialisti.it/documenti-studio/",
         lambda t: t == "cndcec-documento",
         "Check list, modelli, schemi di relazione e verbali, linee guida e vademecum del Consiglio nazionale: "
         "titolo, area e link ai PDF (il testo integrale resta sul sito del CNDCEC)."),
        ("sari", "SARI – Registro Imprese (CCIAA Napoli)", "Schede operative",
         "https://supportospecialisticori.infocamere.it/sariWeb/na", lambda t: t == "sari-scheda",
         "Schede su adempimenti, importi e allegati delle pratiche al Registro Imprese."),
        ("ader", "Agenzia delle entrate-Riscossione", "Schede operative",
         "https://www.agenziaentrateriscossione.gov.it/it/Per-saperne-di-piu/", lambda t: t.startswith("ader-"),
         "Pagine del sito AdER (rottamazioni dalla ter alla quinquies, anche per gli enti territoriali, saldo e stralcio, "
         "stralcio dei debiti fino a mille euro, rateizzazione, sospensione, annullamento, procedure, schede sui "
         "provvedimenti normativi in materia di riscossione, novità e comunicati) e testo dei PDF informativi "
         "(FAQ, guide, comunicati stampa). AdER non pubblica circolari proprie: la prassi sulle definizioni è "
         "nelle circolari dell'Agenzia delle Entrate."),
        ("suap", "SUAP – Impresainungiorno.gov.it", "Schede operative",
         "https://www.impresainungiorno.gov.it/web/l-impresa-e-il-comune/requisiti-e-funzioni-del-suap",
         lambda t: t == "suap-scheda",
         "Portale nazionale degli Sportelli unici per le attività produttive (Camere di commercio, Comuni e MIMIT): "
         "testo delle pagine su funzioni e requisiti del SUAP (DPR 160/2010), avvio di impresa, SCIA e ComUnica, "
         "SSU e procedimenti delle amministrazioni centrali, guide dell'Help Desk e regole tecniche. "
         "Il DPR 160/2010 è nella normativa (Normattiva)."),
        ("cortecost", "Corte costituzionale", "Giurisprudenza", "https://dati.cortecostituzionale.it/",
         lambda t: t.startswith("corte-cost"),
         "Sentenze e ordinanze dal 2001 in materia tributaria, previdenziale e d'impresa, con testo integrale "
         "(epigrafe, motivazione e dispositivo) dagli open data ufficiali della Corte, licenza CC BY-SA 3.0. "
         "Il link apre la scheda della pronuncia sul sito della Corte"),
        ("ateco", "ATECO 2025 (InfoCamere/ISTAT)", "Guide operative", "https://ateco.infocamere.it/",
         lambda t: t == "ateco", "Classificazione completa con note di inclusione ed esclusione, una scheda per divisione."),
        ("studio", "Documenti dello studio", "Documenti dello studio", "", lambda t: t == "documento-studio",
         "Documenti caricati dallo studio: materiale interno, non è norma né prassi"),
    ]
    for o, (fid, nome, cat, url, pred, descr) in enumerate(extra, 3):
        n = n_di(pred)
        if n:
            c = (cop_di(pred) if fid in ("inps", "mef", "gu", "ministeri", "cortecost")
                 else (f"{n} documento" if n == 1 else f"{n} documenti") if fid == "studio" else f"{n} schede")
            base_json["fonti"].append({"id": fid, "nome": nome, "cat": cat, "url": url, "copertura": f"{c}. {descr}", "ord": o})
    (arch / "base.json").write_text(json.dumps(base_json, ensure_ascii=False, indent=0), encoding="utf-8")
    tot = sum(f.stat().st_size for f in (arch / "testi").glob("*.json"))
    # la pagina pubblicata può contenere al massimo 256 MiB: atti e testi vanno compressi in gzip.
    # Il server degli artifact non serve file .gz: il gzip è salvato in base64 come .gz.txt
    # (la pagina lo decodifica e decomprime nel browser con DecompressionStream)
    import base64, gzip
    for f in arch.rglob("*.gz*"):
        if f.name not in ("notizie.json.gz.txt", "articoli_indice.json.gz.txt", "normativa_indice.json.gz.txt"):
            f.unlink()
    for f in [arch / "atti.json", *sorted((arch / "testi").glob("*.json"))]:
        dati = base64.b64encode(gzip.compress(f.read_bytes(), compresslevel=9, mtime=0))
        f.with_name(f.name + ".gz.txt").write_bytes(dati)
        f.unlink()
    esporta_vigenza(base, arch)
    # articoli di dottrina e notizie per ogni voce dell'Indice (archivio/articoli_indice.json.gz.txt)
    try:
        import articoli_indice
        articoli_indice.main(["--dir", str(base), "--out", str(out)])
    except Exception as e:  # l'archivio resta valido anche senza gli articoli dell'indice
        print(f"! Articoli per l'indice non calcolati: {e}")
    # normativa di riferimento per ogni voce (articoli più citati dalla prassi) e testate scritte per le voci
    try:
        import normativa_indice
        normativa_indice.main(["--dir", str(base), "--out", str(out)])
    except Exception as e:
        print(f"! Normativa per l'indice non calcolata: {e}")
    src_t = base / "testate_indice.json"
    if src_t.exists():
        import shutil
        shutil.copyfile(src_t, arch / "testate_indice.json")
        print(f"Testate dell'indice copiate in {arch / 'testate_indice.json'}")
    # link agli approfondimenti SEAC per voce (solo titolo e indirizzo, vedi link_seac.py)
    src_l = base / "link_seac.json"
    if src_l.exists():
        import shutil
        shutil.copyfile(src_l, arch / "link_seac.json")
        print(f"Link SEAC dell'indice copiati in {arch / 'link_seac.json'}")
    compr = sum(f.stat().st_size for f in arch.rglob("*.gz.txt"))
    senza = sum(1 for r in atti if not r["materie"])
    print(f"{len(atti)} atti esportati ({senza} senza materia), {k} file di testo per {tot / 1e6:.1f} MB "
          f"({compr / 1e6:.1f} MB compressi, atti e testi in .json.gz.txt) in {arch}")


if __name__ == "__main__":
    main()
