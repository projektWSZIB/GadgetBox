[CmdletBinding()]
param(
    [string]$Database = $(
        if ([string]::IsNullOrWhiteSpace($env:PGDATABASE)) {
            'gadgetbox_gb14_test'
        }
        else {
            $env:PGDATABASE
        }
    ),
    [string]$RunIds = '5,8',
    [string]$StatusRunIds = '5,8,11',
    [string]$PsqlCommand = 'psql'
)

$ErrorActionPreference = 'Stop'

# Allow only comma-separated positive integer run IDs; this value is passed
# to psql as a variable and later cast to bigint[] by the SQL file.
if ($RunIds -notmatch '^\d+(,\d+)*$') {
    throw "Nieprawidlowy format RunIds '$RunIds'. Uzyj np. '5,8'."
}

if ($StatusRunIds -notmatch '^\d+(,\d+)*$') {
    throw "Nieprawidlowy format StatusRunIds '$StatusRunIds'. Uzyj np. '5,8,11'."
}

if ([string]::IsNullOrWhiteSpace($Database)) {
    throw 'Parametr Database nie moze byc pusty.'
}

# Resolve the repository root from this script's location (etl/tests), not
# from the caller's working directory or a user-specific absolute path.
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$sqlPath = Join-Path $repoRoot 'etl\tests\GB15_sales_mart_prototype.sql'

if (-not (Test-Path -LiteralPath $sqlPath -PathType Leaf)) {
    throw "Nie znaleziono pliku SQL: $sqlPath"
}

try {
    $null = Get-Command $PsqlCommand -ErrorAction Stop
}
catch {
    throw "Nie znaleziono psql ('$PsqlCommand'). Dodaj PostgreSQL bin do PATH lub podaj -PsqlCommand z lokalna sciezka do psql.exe."
}

Write-Host 'GB-15: uruchomienie prototypu sprzedazy netto'
Write-Host "Repozytorium: $repoRoot"
Write-Host "Baza: $Database"
Write-Host "shop run_id (orders/lines/payments): $RunIds"
Write-Host "shop run_id (status history): $StatusRunIds"
Write-Host 'Rola SQL: gb_transform'
Write-Host ''

# Connection parameters (PGHOST, PGPORT, PGUSER, PGPASSFILE, etc.) are read
# from the caller's local libpq environment. No credentials are stored here.
# The login must be allowed to SET ROLE gb_transform.
$psqlArgs = @(
    '-X',
    '-v', 'ON_ERROR_STOP=1',
    '-v', "run_ids=$RunIds",
    '-v', "status_run_ids=$StatusRunIds",
    '-d', $Database,
    '-c', 'SET ROLE gb_transform;',
    '-f', $sqlPath,
    '-c', 'RESET ROLE;'
)

& $PsqlCommand @psqlArgs
$psqlExitCode = $LASTEXITCODE

if ($psqlExitCode -ne 0) {
    throw "psql zakonczyl prace kodem $psqlExitCode. Sprawdz polaczenie, SET ROLE, run_ids oraz status_run_ids. SQL przerywa tez wykonanie przy pustym zakresie lub brakujacej historii statusow."
}

Write-Host ''
Write-Host 'GB-15: wykonanie zakonczone poprawnie.'
