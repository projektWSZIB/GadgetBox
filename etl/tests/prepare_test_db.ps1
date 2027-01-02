[CmdletBinding()]
param(
    [ValidatePattern('^gadgetbox_gb14_[a-z0-9_]+$')]
    [string]$Database = 'gadgetbox_gb14_acceptance',
    [string]$PostgresBin
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
# Match the default PostgreSQL locations used by db/Uruchom-GadgetBox.ps1.
if (-not $PostgresBin) {
    $portableBin = Join-Path $env:LOCALAPPDATA 'GadgetBox\PostgreSQL17\runtime\pgsql\bin'
    $PostgresBin = 'C:\Program Files\PostgreSQL\17\bin'
    if ((Test-Path -LiteralPath (Join-Path $portableBin 'psql.exe') -PathType Leaf) -and
        (Test-Path -LiteralPath (Join-Path $portableBin 'createdb.exe') -PathType Leaf)) {
        $PostgresBin = $portableBin
    }
}
$psql = Join-Path $PostgresBin 'psql.exe'
$createdb = Join-Path $PostgresBin 'createdb.exe'
if (-not (Test-Path -LiteralPath $psql -PathType Leaf) -or
    -not (Test-Path -LiteralPath $createdb -PathType Leaf)) {
    throw "PostgreSQL 17 client tools not found in '$PostgresBin'. Run GB-13 Start first or pass -PostgresBin."
}
$oldPass = $env:PGPASSFILE
$oldOptions = $env:PGOPTIONS
$oldEncoding = $env:PGCLIENTENCODING
$env:PGPASSFILE = Join-Path $env:LOCALAPPDATA 'GadgetBox\PostgreSQL17\pgpass.conf'
$env:PGCLIENTENCODING = 'UTF8'
Remove-Item Env:PGOPTIONS -ErrorAction SilentlyContinue
$conn = @('-h','127.0.0.1','-p','55432','-U','gadgetbox_admin','-w')
try {
    $exists = & $psql @conn -X -qAt -v ON_ERROR_STOP=1 -d postgres -c "SELECT 1 FROM pg_database WHERE datname='$Database'"
    if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL connection failed. Run GB-13 Start first.' }
    if ($exists -eq '1') { throw "Database $Database already exists. Choose a new -Database; nothing deleted." }
    & $createdb @conn --maintenance-db=postgres $Database
    if ($LASTEXITCODE -ne 0) { throw 'Database creation failed.' }
    foreach ($file in Get-ChildItem (Join-Path $root 'db\migrations') -Filter '*.sql' | Sort-Object Name) {
        & $psql @conn -X -q -v ON_ERROR_STOP=1 -d $Database -f $file.FullName
        if ($LASTEXITCODE -ne 0) { throw "Migration failed: $($file.Name)" }
    }
    # Intentionally do not load db/demo. Acceptance starts with empty staging.
    & $psql @conn -X -v ON_ERROR_STOP=1 -d $Database -c 'SELECT count(*) AS staging_runs FROM staging.load_run'
    if ($LASTEXITCODE -ne 0) { throw 'Schema check failed.' }
    Write-Host "Created empty acceptance database: $Database"
} finally {
    $env:PGPASSFILE = $oldPass
    $env:PGOPTIONS = $oldOptions
    $env:PGCLIENTENCODING = $oldEncoding
}
