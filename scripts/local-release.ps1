param([switch]$Launch)
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
$python = (Resolve-Path '.venv/Scripts/python.exe').Path
$env:NEXT_TELEMETRY_DISABLED = '1'
$env:CLIENTOPS_TEST_COMMERCE = '1'
function Invoke-ReleaseStep {
    param([string]$Program, [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE) { throw "$Program failed with exit code $LASTEXITCODE" }
}
Invoke-ReleaseStep $python @('-m','clientops.dbconfig')
Invoke-ReleaseStep docker @('compose','-f','compose.commerce.yaml','up','-d','--build','--wait')
Invoke-ReleaseStep $python @('-m','pip','check')
Invoke-ReleaseStep $python @('-m','ruff','check','clientops','tests','commerce','migrations')
Invoke-ReleaseStep $python @('-m','ruff','format','--check','clientops','tests','commerce','migrations')
Invoke-ReleaseStep $python @('scripts/verify_compose.py')
foreach ($step in 'build','typecheck','test') {
    Invoke-ReleaseStep npm.cmd @('--prefix','frontend','run',$step)
}
if ($Launch) {
    Invoke-ReleaseStep docker @('compose','up','-d','--wait')
    Invoke-ReleaseStep $python @('-m','alembic','upgrade','head')
    Invoke-ReleaseStep $python @('-m','clientops.setup_accounts')
    foreach ($port in 8000,8110,8111,8112,8113) {
        if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
            throw "Port $port is already in use. Stop the previous instance before launching."
        }
    }
    New-Item -ItemType Directory -Force .tools | Out-Null
    foreach ($service in 'worker','runtime') {
        $arguments = @('-m',"clientops.$service")
        if ($service -eq 'runtime') { $arguments += '--temporal' }
        $process = Start-Process -FilePath $python -ArgumentList $arguments -WindowStyle Hidden -PassThru -RedirectStandardError ".tools/$service.err" -RedirectStandardOutput ".tools/$service.out"
        Write-Output "$service PID $($process.Id)"
    }
    foreach ($attempt in 1..60) {
        Start-Sleep -Seconds 1
        try {
            $health = Invoke-RestMethod http://127.0.0.1:8000/health -TimeoutSec 2
            $card = Invoke-RestMethod http://127.0.0.1:8113/.well-known/agent-card.json -TimeoutSec 2
            if ($health.authentication -eq 'oidc' -and $card.name) { Write-Output 'Local release ready'; return }
        } catch { continue }
    }
    throw 'Check .tools/runtime.err and .tools/worker.err'
}
