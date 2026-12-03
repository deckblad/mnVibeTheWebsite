<#
.SYNOPSIS
Copy the Drupal dump and the private exclusions file to a server VM, ready
for scripts/import-legacy.sh.

.DESCRIPTION
Run on your Windows PC from the repo folder. Uses PuTTY's plink and pscp,
so your key must be loaded in Pageant. Copies to /home/<user>/import/ on
the VM, creating that folder if needed.

.EXAMPLE
.\scripts\copy-import-files.ps1
Copies the newest .ignored\*.sql.gz and .ignored\migration-exclusions.toml
to staging (10.0.0.150).

.EXAMPLE
.\scripts\copy-import-files.ps1 10.0.0.160 -Dump .ignored\other-dump.sql.gz
#>
param(
    [Parameter(Position = 0)]
    [string]$Server = "10.0.0.150",   # staging; production is 10.0.0.160
    [string]$Dump,
    [string]$Exclusions = ".ignored\migration-exclusions.toml",
    [string]$User = "deploy"
)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

foreach ($tool in "plink", "pscp") {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        throw "$tool not found. Install PuTTY (it includes plink and pscp) and make sure it is on PATH."
    }
}

if (-not $Dump) {
    $newest = Get-ChildItem ".ignored\*.sql.gz" -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not $newest) { throw "No .sql.gz dump in .ignored\. Pass one with -Dump." }
    $Dump = $newest.FullName
}
if (-not (Test-Path $Dump -PathType Leaf)) { throw "Dump not found: $Dump" }
if (-not (Test-Path $Exclusions -PathType Leaf)) { throw "Exclusions file not found: $Exclusions" }

$target = "$User@$Server"
Write-Host "==> Copying to ${target}:import/"
Write-Host "    dump:       $Dump"
Write-Host "    exclusions: $Exclusions"

# -batch: fail instead of prompting (e.g. if Pageant has no key loaded).
& plink -batch $target "mkdir -p ~/import && test -w ~/import"
if ($LASTEXITCODE -ne 0) {
    throw "Can't write to ~/import on $Server. If it exists but is owned by root, run there: sudo chown ${User}:${User} ~/import"
}

& pscp -batch $Dump $Exclusions "${target}:/home/$User/import/"
if ($LASTEXITCODE -ne 0) { throw "pscp failed." }

Write-Host "Done. On the VM: cd /srv/mnvibe && bash scripts/import-legacy.sh"
