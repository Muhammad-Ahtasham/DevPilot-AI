# Windows equivalent of the Makefile:  .\scripts\dev.ps1 <target>
param(
    [Parameter(Mandatory)]
    [ValidateSet("install", "backend", "frontend", "demo", "test", "lint", "typecheck",
        "migrate", "sandbox", "docker-up", "docker-down")]
    [string]$Target
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

function Invoke-In([string]$dir, [scriptblock]$command) {
    Push-Location (Join-Path $root $dir)
    try {
        & $command
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    finally { Pop-Location }
}

switch ($Target) {
    "install" {
        # A python.org or Store interpreter passes Smart App Control; uv's own may not.
        Invoke-In "backend" { uv sync --python-preference only-system }
        Invoke-In "frontend" { npm ci }
    }
    "backend" { Invoke-In "backend" { uv run python -m devpilot.main } }
    "frontend" { Invoke-In "frontend" { npm run dev } }
    "demo" { Invoke-In "backend" { uv run python ../scripts/demo.py } }
    "test" {
        Invoke-In "backend" { uv run python -m pytest }
        Invoke-In "frontend" { npm test }
    }
    "lint" { Invoke-In "backend" { uv run python -m ruff check src tests migrations } }
    "typecheck" {
        Invoke-In "backend" { uv run python -m mypy }
        Invoke-In "frontend" { npm run typecheck }
    }
    "migrate" { Invoke-In "backend" { uv run python -m alembic upgrade head } }
    "sandbox" { Invoke-In "." { docker build -t devpilot-sandbox:latest -f docker/sandbox.Dockerfile docker } }
    "docker-up" { Invoke-In "." { docker compose up --build } }
    "docker-down" { Invoke-In "." { docker compose down } }
}
