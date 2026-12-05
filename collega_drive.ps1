# Collega rclone a Google Drive con il proprio client ID e aggiorna il secret RCLONE_CONF su GitHub.
# Da eseguire sul PC: chiede client ID e client secret (non vengono mostrati né salvati nel repository).
$ErrorActionPreference = "Stop"
$rclone = (Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages" -Recurse -Filter rclone.exe | Select-Object -First 1).FullName
$gh = "C:\Program Files\GitHub CLI\gh.exe"
if (-not $rclone) { throw "rclone non trovato" }

Write-Host "Incolla i dati del client OAuth creato su Google Cloud (tasto destro per incollare, poi Invio)." -ForegroundColor Cyan
$id = (Read-Host "ID client").Trim()
$sec = Read-Host "Client secret" -AsSecureString
$secTxt = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)).Trim()
if ($id -notmatch '\.apps\.googleusercontent\.com$') { throw "L'ID client deve finire con .apps.googleusercontent.com" }

$ErrorActionPreference = "Continue"
& $rclone config update gdrive "client_id=$id" "client_secret=$secTxt" --non-interactive *> $null
if ($LASTEXITCODE -ne 0) { throw "Configurazione di rclone non riuscita" }
Write-Host "`nOra si apre il browser: entra con il tuo account Google e consenti l'accesso." -ForegroundColor Cyan
Write-Host "Se Google avvisa 'app non verificata': Avanzate -> Vai a ... (non sicura). L'app e' la tua." -ForegroundColor Cyan
& $rclone config reconnect gdrive: --auto-confirm *> $null
if ($LASTEXITCODE -ne 0) { throw "Autorizzazione nel browser non completata: rilancia lo script" }

$n = & $rclone lsd gdrive: 2>$null | Select-String "Banca dati fiscale"
if (-not $n) { throw "Accesso non riuscito: Drive non risponde" }
Get-Content "$env:APPDATA\rclone\rclone.conf" -Raw | & $gh secret set RCLONE_CONF --repo stsilvestro/banca-dati-fiscale-cloud
Write-Host "`nFatto: rclone usa il tuo client ID e il secret RCLONE_CONF su GitHub e' aggiornato." -ForegroundColor Green
