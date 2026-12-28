param([switch]$Stop, [switch]$Rebuild, [switch]$Pilot, [switch]$RepairLab)
$ErrorActionPreference = 'Stop'
$oldPath = $env:Path
$oldTelemetry = $env:NEXT_TELEMETRY_DISABLED
Push-Location $PSScriptRoot

function Invoke-ClientOpsStep {
    param([string]$Program, [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program failed (exit $LASTEXITCODE)." }
}

function Test-ClientOpsService([string]$Service) {
    try {
        if ($Service -eq 'runtime') {
            $health = Invoke-RestMethod "http://127.0.0.1:8000/health" -TimeoutSec 2
            return ($health.status -eq 'ok' -and $health.orchestration -eq 'temporal' -and $health.authentication -eq 'oidc')
        }
        $port = 8110
        foreach ($role in 'diagnostics','changes','critic','communication') {
            $card = Invoke-RestMethod "http://127.0.0.1:$port/.well-known/agent-card.json" -TimeoutSec 2
            if ($card.name -ne "clientops-$role") { return $false }
            $port++
        }
        return $true
    } catch { return $false }
}

function Stop-ClientOpsService([string]$Service) {
    $file = ".tools/start-$Service.json"
    if (!(Test-Path $file)) { return }
    $saved = Get-Content $file -Raw | ConvertFrom-Json
    $proc = Get-Process -Id $saved.id -ErrorAction SilentlyContinue
    if ($proc -and $proc.StartTime.ToFileTimeUtc().ToString() -eq $saved.started -and $proc.Path -eq $python) {
        Invoke-ClientOpsStep taskkill.exe @('/PID',"$($proc.Id)",'/T','/F')
    }
    Remove-Item -LiteralPath $file
}

function Initialize-ClientOpsSamples {
    $tasks = Get-Content examples/pilots/tasks/package.json -Raw | ConvertFrom-Json
    $express = '.tools\node17\node_modules\express\package.json'
    if (!(Test-Path $express) -or (Get-Content $express -Raw | ConvertFrom-Json).version -ne $tasks.dependencies.express) {
        New-Item -ItemType Directory -Force .tools/node17 | Out-Null
        Invoke-ClientOpsStep npm.cmd @('--prefix','.tools/node17','install','--prefer-offline','--ignore-scripts','--no-fund','--no-audit',"express@$($tasks.dependencies.express)")
    }

    $java = Join-Path $PSScriptRoot '.tools\java17'
    $maven = Join-Path $java 'apache-maven-3.9.9\bin\mvn.cmd'
    if (!(Test-Path $maven)) { $maven = 'mvn.cmd' }
    $previousJava = $env:JAVA_HOME
    try {
        if (Test-Path "$java\jdk21.0.13_1\bin\javac.exe") { $env:JAVA_HOME = "$java\jdk21.0.13_1" }
        if (!(Get-Command $maven -ErrorAction SilentlyContinue) -or
            (!(Test-Path "$env:JAVA_HOME\bin\javac.exe") -and !(Get-Command javac.exe -ErrorAction SilentlyContinue))) {
            Write-Warning 'Optional inventory sample needs JDK 21 and Maven 3.9. The dashboard can run without them.'
            return
        }
        $pom = 'examples/pilots/inventory/pom.xml'
        $hash = & $python -c "import hashlib,pathlib,sys; print(hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest())" $pom
        if ($LASTEXITCODE) { throw 'Cannot read inventory dependencies.' }
        $stamp = '.tools\inventory-pom.sha256'
        $cache = "$java\repository"
        $options = @('-q','-B','-f',$pom,'package')
        if (Test-Path $cache) { $options += "-Dmaven.repo.local=$cache" }
        $jar = 'examples/pilots/inventory/target/inventory-1.0.jar'
        if (!(Test-Path $stamp) -or (Get-Content $stamp) -ne $hash -or !(Test-Path $jar)) {
            Write-Host 'Preparing the Spring Boot sample with Maven...'
            & $maven -o @options
            if ($LASTEXITCODE -ne 0) { Invoke-ClientOpsStep $maven $options }
            Set-Content $stamp $hash
        }
    } finally {
        $env:JAVA_HOME = $previousJava
    }
}

try {
    $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    $env:Path = "$env:ProgramFiles\Docker\Docker\resources\bin;$env:ProgramFiles\nodejs;$oldPath"
    $env:NEXT_TELEMETRY_DISABLED = '1'
    if ($Stop -and $Pilot) {
        if (Test-Path deploy/state/env) { Invoke-ClientOpsStep $python @('deploy/manage.py','stop') }
        return
    }
    if ($Stop) {
        foreach ($service in 'runtime','worker') { Stop-ClientOpsService $service }
        Invoke-ClientOpsStep docker @('compose','-f','compose.commerce.yaml','stop')
        Invoke-ClientOpsStep docker @('compose','stop')
        return
    }
    New-Item -ItemType Directory -Force .tools | Out-Null
    if (!(Test-Path $python)) {
        $localPython = '.tools\python\cpython-3.12-windows-x86_64-none\python.exe'
        if (Test-Path $localPython) {
            Invoke-ClientOpsStep $localPython @('-m','venv','.venv')
        } elseif (Get-Command py.exe -ErrorAction SilentlyContinue) {
            Invoke-ClientOpsStep py.exe @('-3.12','-m','venv','.venv')
        } else {
            throw 'Install Python 3.12 with the Windows Python launcher, then retry.'
        }
    }
    $requirements = & $python -c "import hashlib,pathlib; print(':'.join(hashlib.sha256(pathlib.Path(f).read_bytes()).hexdigest() for f in ['requirements.txt','requirements-dev.txt']))"
    if ($LASTEXITCODE) { throw 'Cannot read dependency files.' }
    $stamp = '.venv\clientops-requirements.txt'
    if (!(Test-Path $stamp) -or (Get-Content $stamp) -ne $requirements) {
        Invoke-ClientOpsStep $python @('-m','pip','install','--disable-pip-version-check','-r','requirements-dev.txt')
        Set-Content $stamp $requirements
    }
    if (!(Get-Command npm.cmd -ErrorAction SilentlyContinue)) { throw 'Install Node.js 24 with npm first.' }
    if (!(Get-Command docker -ErrorAction SilentlyContinue)) { throw 'Install Docker Desktop first.' }
    function Test-ClientOpsDocker {
        cmd.exe /d /c "docker info >nul 2>&1"
        return ($LASTEXITCODE -eq 0)
    }
    if (!(Test-ClientOpsDocker)) {
        Write-Host 'Waiting for Docker Desktop...'
        Start-Process -WindowStyle Hidden -FilePath "$env:ProgramFiles\Docker\Docker\Docker Desktop.exe"
        $deadline = (Get-Date).AddMinutes(3)
        while (!(Test-ClientOpsDocker)) {
            if ((Get-Date) -gt $deadline) { throw 'Docker Desktop did not become ready.' }
            Start-Sleep -Seconds 3
        }
    }
    $installed = Get-Item frontend/node_modules/.package-lock.json -ErrorAction SilentlyContinue
    $install = !$installed -or !(Test-Path frontend/node_modules/.bin/next.cmd) -or (Get-Item frontend/package-lock.json).LastWriteTimeUtc -gt $installed.LastWriteTimeUtc
    if ($install) {
        Invoke-ClientOpsStep npm.cmd @('--prefix','frontend','ci','--no-audit','--no-fund')
    }
    Initialize-ClientOpsSamples
    if ($RepairLab) {
        if ($Pilot) { throw 'The repair lab uses only the loopback development dashboard.' }
        Invoke-ClientOpsStep $python @('-m','clientops.prepare_lab')
        Invoke-ClientOpsStep docker @('build','-t','clientops-sandbox:23','sandbox')
        Write-Host 'Repair lab prepared. Use north-admin on http://127.0.0.1:8000/#repair-lab with local Ollama and qwen3.5:9b.'
    }
    if ($Pilot) {
        if (!(Test-Path deploy/state/env)) { Invoke-ClientOpsStep $python @('deploy/configure.py') }
        $action = if ($Rebuild) { 'install' } else { 'start' }
        Invoke-ClientOpsStep $python @('deploy/manage.py',$action)
        return
    }
    Invoke-ClientOpsStep $python @('-m','clientops.dbconfig')
    Invoke-ClientOpsStep docker @('compose','up','-d','--wait','--wait-timeout','240')
    # Reuse cached layers and pick up checkout protocol updates.
    Invoke-ClientOpsStep docker @('compose','-f','compose.commerce.yaml','up','-d','--build','--wait','--wait-timeout','240')
    Invoke-ClientOpsStep $python @('-m','alembic','upgrade','head')
    Invoke-ClientOpsStep $python @('-m','clientops.setup_accounts')
    Invoke-ClientOpsStep $python @('-m','clientops.setup_viewer')

    $inputs = @(Get-ChildItem frontend -File | Where-Object { $_.Extension -in '.ts','.tsx','.css','.json','.mjs' })
    $inputs += @(Get-ChildItem frontend/pages -File -Recurse)
    $inputs += Get-Item docs/evaluation.json
    $output = Get-Item frontend/out/index.html -ErrorAction SilentlyContinue
    if ($install -or $Rebuild -or !$output -or !(Test-Path frontend/out/_next) -or ($inputs | Where-Object LastWriteTimeUtc -gt $output.LastWriteTimeUtc)) {
        Write-Host 'Building the dashboard...'
        Invoke-ClientOpsStep npm.cmd @('--prefix','frontend','run','build')
    }
    foreach ($service in 'worker','runtime') {
        if (Test-ClientOpsService $service) { Write-Host "$service already running"; continue }
        $ports = if ($service -eq 'runtime') { 8000 } else { 8110..8113 }
        if (Get-NetTCPConnection -LocalPort $ports -State Listen -ErrorAction SilentlyContinue) {
            throw "Port conflict for $service on $ports. Check existing processes before retrying."
        }
        $arguments = @('-m',"clientops.$service")
        if ($service -eq 'runtime') { $arguments += '--temporal' }
        $proc = Start-Process -FilePath $python -ArgumentList $arguments -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -PassThru -RedirectStandardError ".tools/start-$service.err" -RedirectStandardOutput ".tools/start-$service.out"
        @{id=$proc.Id;started=$proc.StartTime.ToFileTimeUtc().ToString()} | ConvertTo-Json | Set-Content ".tools/start-$service.json"
        $deadline = (Get-Date).AddSeconds(90)
        while (!(Test-ClientOpsService $service)) {
            if ($proc.HasExited -or (Get-Date) -gt $deadline) {
                Stop-ClientOpsService $service
                throw "Check .tools/start-$service.err for startup errors."
            }
            Start-Sleep -Seconds 1
        }
    }
    Write-Host 'ClientOps ready at http://127.0.0.1:8000/   Product guide: http://127.0.0.1:8000/launch   Stop with .\clientops.cmd -Stop' -ForegroundColor Green
} finally {
    $env:Path = $oldPath
    $env:NEXT_TELEMETRY_DISABLED = $oldTelemetry
    Pop-Location
}
