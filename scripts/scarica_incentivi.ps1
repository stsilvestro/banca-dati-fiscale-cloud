# Scarica ogni notte gli open data degli incentivi (MIMIT, licenza IODL 2.0) e li carica su Drive,
# dove il workflow aggiorna.yml li prende per la sezione Bandi della banca dati.
# Eccezione autorizzata alla regola "download solo in cloud": il sito del MIMIT blocca i server cloud.
# Attività pianificata di Windows "scarica-incentivi" (ogni giorno alle 00:30 e all'accesso).

$ErrorActionPreference = 'Stop'
$url   = 'https://www.incentivitalia.gov.it/open-data/incentivi/OpenData_Incentivi.json'
$dir   = Join-Path $env:USERPROFILE 'Documents\BancaDatiFiscale\incentivi'
$parz  = Join-Path $dir 'OpenData_Incentivi.json.part'
$file  = Join-Path $dir 'OpenData_Incentivi.json'
$log   = Join-Path $dir 'scarica_incentivi.log'
$dest  = 'gdrive_b:Banca dati fiscale - motore/incentivi'
New-Item -ItemType Directory -Force $dir | Out-Null
function Scrivi($t) { "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  $t" | Add-Content -Encoding utf8 $log }

# una volta al giorno basta: il file si rinnova verso le 4 di notte (lo scaricamento delle 00:30 prende quello del giorno prima)
if ((Test-Path $file) -and ((Get-Item $file).LastWriteTime.Date -eq (Get-Date).Date)) { Scrivi 'già scaricato oggi'; exit 0 }

$rclone = (Get-Command rclone -ErrorAction SilentlyContinue).Source
if (-not $rclone) { $rclone = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages" -Recurse -Filter rclone.exe -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName }
if (-not $rclone) { Scrivi 'rclone non trovato'; exit 1 }

Remove-Item $parz -ErrorAction SilentlyContinue
$ok = $false
for ($i = 1; $i -le 8; $i++) {
  & "$env:SystemRoot\System32\curl.exe" -sS -L --fail -C - --connect-timeout 30 --max-time 900 -A 'Mozilla/5.0' -o $parz $url
  if ($LASTEXITCODE -eq 0) { $ok = $true; break }
  Scrivi "tentativo $i non riuscito (curl $LASTEXITCODE), riprendo"
  Start-Sleep -Seconds (20 * $i)
}
if (-not $ok) { Scrivi 'download non riuscito'; exit 1 }

# se il MIMIT ha messo il sito in manutenzione risponde con una pagina HTML: non è un guasto nostro
if ((Get-Content $parz -TotalCount 40 -Encoding utf8 | Out-String) -match 'manutenzione') { Scrivi 'sito MIMIT in manutenzione, riprovo alla prossima esecuzione'; Remove-Item $parz -ErrorAction SilentlyContinue; exit 1 }

# controllo: deve essere un elenco JSON di almeno 1000 incentivi
try {
  $n = (Get-Content $parz -Raw -Encoding utf8 | ConvertFrom-Json).Count
} catch { $n = 0 }
if ($n -lt 1000) { Scrivi "file non valido ($n voci): non caricato"; exit 1 }
Move-Item -Force $parz $file

& $rclone copy $file $dest --checksum
if ($LASTEXITCODE -ne 0) { Scrivi "caricamento su Drive non riuscito (rclone $LASTEXITCODE)"; exit 1 }
Scrivi "ok: $n incentivi, $([math]::Round((Get-Item $file).Length/1MB,1)) MB caricati su Drive"
