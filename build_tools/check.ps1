# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

param(
    [switch]$Browser,
    [switch]$Build,
    [ValidateSet('onedir','onefile','both')][string]$Mode = 'both'
)
$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    $python = Join-Path (Get-Location).Path '.venv/Scripts/python.exe'
    & .\build_tools\build_voice.cmd
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
    if ($Browser -and -not $env:PYMIC_TEST_BROWSER) {
        $env:PLAYWRIGHT_BROWSERS_PATH = Join-Path (Get-Location).Path 'build/playwright'
        & $python -m playwright install chromium --only-shell
        if ($LASTEXITCODE) { exit $LASTEXITCODE }
        $env:PYMIC_TEST_BROWSER = (Get-ChildItem -LiteralPath $env:PLAYWRIGHT_BROWSERS_PATH -Recurse -Filter 'chrome-headless-shell.exe' | Select-Object -First 1).FullName
        if (-not $env:PYMIC_TEST_BROWSER) { throw 'Chromium headless shell was not found' }
    }
    & $python -m ruff format --check .
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
    & $python -m ruff check .
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
    & $python -m pytest -q
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
    if ($Build) {
        & $python build_dist.py --mode $Mode
        if ($LASTEXITCODE) { exit $LASTEXITCODE }
    }
} finally {
    Pop-Location
}
