$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression.FileSystem
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$source = Join-Path $root 'data_seed_bundle/reference/AcuityFlow_EC2_RBAC_MVP_DDL_and_S3.docx'
$target = Join-Path $root 'docker/postgres/01-schema.sql'
$archive = [System.IO.Compression.ZipFile]::OpenRead($source)
try {
    $reader = [System.IO.StreamReader]::new($archive.GetEntry('word/document.xml').Open())
    try { $document = [xml]$reader.ReadToEnd() } finally { $reader.Dispose() }
} finally { $archive.Dispose() }
$ns = [System.Xml.XmlNamespaceManager]::new($document.NameTable)
$ns.AddNamespace('w', 'http://schemas.openxmlformats.org/wordprocessingml/2006/main')
$paragraphs = @($document.SelectNodes('//w:p', $ns) | ForEach-Object {
    ($_.SelectNodes('.//w:t', $ns) | ForEach-Object { $_.'#text' }) -join ''
} | Where-Object { $_.Trim() })
$tables = @($paragraphs | Where-Object { $_ -match '^CREATE TABLE ' })
if ($tables.Count -ne 40) { throw "Expected 40 tables; found $($tables.Count)" }
$foreignKeys = @($paragraphs | Where-Object { $_ -match '^ALTER TABLE ' -and $_ -match 'FOREIGN KEY' })
$indexes = @($paragraphs | Where-Object { $_ -match '^CREATE (UNIQUE )?INDEX ' -or $_ -match '^ALTER TABLE .* EXCLUDE ' })
$bootstrap = $paragraphs | Where-Object { $_ -match '^BEGIN;CREATE EXTENSION' } | Select-Object -First 1
$rbacSeed = $paragraphs | Where-Object { $_ -match '^INSERT INTO people.roles' } | Select-Object -First 1
$rbacSeed = $rbacSeed -replace '(?<=[A-Za-z0-9_)])JOIN ', ' JOIN '
$rbacHelpers = $paragraphs | Where-Object { $_ -match '^CREATE FUNCTION people.has_role' } | Select-Object -First 1
$hardening = @($paragraphs | Where-Object {
    $_ -match '^-- Review hardening:' -or
    $_ -match '^-- Deferred final-state guard:' -or
    $_ -match '^ALTER TABLE work\.work_items ADD UNIQUE' -or
    $_ -match '^ALTER TABLE review\.review_submissions ADD UNIQUE'
})
$hardening = @($hardening | ForEach-Object { $_ -replace '^--.*?(?=ALTER TABLE |CREATE FUNCTION )', '' })
$hardening = @($hardening | ForEach-Object { $_ -replace 'ALTER TABLE work\.sprint_items ADD COLUMN project_id uuid NOT NULL;', '' })
$hardening = @($hardening | ForEach-Object { $_ -replace "ALTER TABLE review\.reviews ADD COLUMN publication_kind text GENERATED ALWAYS AS \('publication'::text\) STORED;", '' })
$hardening = @($hardening | ForEach-Object { $_ -replace "ALTER TABLE review\.reviews ADD COLUMN publication_state text GENERATED ALWAYS AS \('published'::text\) STORED;", '' })
if (-not $bootstrap -or -not $rbacSeed -or -not $rbacHelpers) { throw 'Missing baseline SQL sections' }
if ($hardening.Count -ne 4) { throw "Expected four hardening sections; found $($hardening.Count)" }
$sql = @(
    '-- Extracted from the bundled Phase 2 reference DDL. Regenerate with scripts/extract_phase2_ddl.ps1.'
    '\set ON_ERROR_STOP on'
    $bootstrap
    $tables
    $foreignKeys
    $indexes
    $rbacSeed
    $rbacHelpers
    $hardening[0]
    'COMMIT;'
) -join "`n`n"
New-Item -ItemType Directory -Force (Split-Path $target) | Out-Null
[System.IO.File]::WriteAllText($target, $sql + "`n", [System.Text.UTF8Encoding]::new($false))
Write-Output "Wrote $($tables.Count) tables, $($foreignKeys.Count) foreign-key groups, $($indexes.Count) index groups, and membership hardening to $target"
