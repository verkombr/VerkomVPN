<#
  Gera dist\VerkomVPN-Setup-<versao>.exe.

  Requisitos (o CI do GitHub ja prepara tudo):
    - Python 3.12 com: pip install pyside6 pywin32 pywinpty pyinstaller
    - Internet (instalador oficial do OpenConnect) ou MSYS2 como alternativa
    - Inno Setup 6

  Uso:
    powershell -ExecutionPolicy Bypass -File packaging\windows\build.ps1 -Msys2Root C:\msys64
    ... -E2E   (instala o servico na maquina e roda o teste de ponta a ponta; exige admin)
#>
param(
    [string]$Msys2Root = "C:\msys64",
    [switch]$E2E
)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

$Root = (Resolve-Path "$PSScriptRoot\..\..").Path
Set-Location $Root
$Version = (python -c "import sys; sys.path.insert(0, 'src'); import verkomvpn; print(verkomvpn.__version__)").Trim()
$Build = Join-Path $Root "build\windows"
$Stage = Join-Path $Build "stage"
$Dist = Join-Path $Root "dist"
Write-Host "==> VerkomVPN $Version para Windows"

if (Test-Path $Build) { Remove-Item -Recurse -Force $Build }
New-Item -ItemType Directory -Force $Build, $Stage, $Dist | Out-Null

function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what falhou (codigo $LASTEXITCODE)" } }

# ---------------------------------------------------------------- 1. app e servico
$pyi = @("--noconfirm", "--clean", "--distpath", "$Build\pyi", "--workpath", "$Build\work",
         "--specpath", "$Build\spec", "--paths", "$Root\src",
         "--icon", "$Root\assets\icons\verkomvpn.ico")
python -m PyInstaller @pyi --windowed --name VerkomVPN `
    --add-data "$Root\assets\icons;assets\icons" "$Root\packaging\windows\gui_entry.py"
Check "PyInstaller (app)"
python -m PyInstaller @pyi --console --name VerkomVPN-Service `
    --hidden-import win32timezone "$Root\packaging\windows\service_entry.py"
Check "PyInstaller (servico)"

# ---------------------------------------------------------------- 2. OpenConnect
# Fonte principal: instalador oficial gerado pelo CI do projeto OpenConnect
# (https://www.infradead.org/openconnect/packages.html). Alternativa: MSYS2.
$oc = Join-Path $Stage "openconnect"
New-Item -ItemType Directory -Force $oc | Out-Null
$OfficialUrl = "https://gitlab.com/openconnect/openconnect/-/jobs/artifacts/master/raw/openconnect-installer-MinGW64-GnuTLS.exe?job=MinGW64/GnuTLS"
$got = $false
try {
    $inst = Join-Path $Build "openconnect-installer.exe"
    Invoke-WebRequest $OfficialUrl -OutFile $inst
    Write-Host ("instalador oficial do OpenConnect, sha256: " + (Get-FileHash $inst).Hash)
    $sevenZip = @("$env:ProgramFiles\7-Zip\7z.exe", "${env:ProgramFiles(x86)}\7-Zip\7z.exe") |
        Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $sevenZip) { throw "7-Zip nao encontrado" }
    $x = Join-Path $Build "openconnect-extract"
    & $sevenZip x -y "-o$x" $inst | Out-Null
    Check "extracao do instalador do OpenConnect"
    $exe = Get-ChildItem $x -Recurse -Filter "openconnect.exe" | Select-Object -First 1
    if (-not $exe) { throw "openconnect.exe nao encontrado no instalador oficial" }
    Get-ChildItem $exe.DirectoryName -File |
        Where-Object { $_.Extension -in ".exe", ".dll", ".js" -and $_.Name -notlike "uninst*" } |
        Copy-Item -Destination $oc
    $got = $true
} catch {
    Write-Host "instalador oficial indisponivel ($_); tentando o MSYS2"
}
if (-not $got) {
    $env:CHERE_INVOKING = "1"
    & "$Msys2Root\usr\bin\bash.exe" -l "$Root\packaging\windows\collect-openconnect.sh" $oc
    Check "coleta do OpenConnect pelo MSYS2"
}
Get-ChildItem $oc | Format-Table Name, Length

if (-not (Test-Path "$oc\vpnc-script-win.js")) {
    Write-Host "vpnc-script-win.js nao veio no MSYS2; baixando do projeto oficial"
    Invoke-WebRequest "https://gitlab.com/openconnect/vpnc-scripts/-/raw/master/vpnc-script-win.js" `
        -OutFile "$oc\vpnc-script-win.js"
}
Write-Host ("vpnc-script-win.js sha256: " + (Get-FileHash "$oc\vpnc-script-win.js").Hash)

# Wintun: DLL assinada oficial, conferida pelo hash publicado em wintun.net
$wtZip = Join-Path $Build "wintun.zip"
Invoke-WebRequest "https://www.wintun.net/builds/wintun-0.14.1.zip" -OutFile $wtZip
$hash = (Get-FileHash $wtZip -Algorithm SHA256).Hash.ToLower()
if ($hash -ne "07c256185d6ee3652e09fa55c0b673e2624b565e02c4b9091c79ca7d2f24ef51") {
    throw "hash do Wintun nao confere: $hash"
}
Expand-Archive $wtZip -DestinationPath "$Build\wintun"
Copy-Item "$Build\wintun\wintun\bin\amd64\wintun.dll" $oc

# o OpenConnect precisa rodar sem o MSYS2 (so com as DLLs copiadas)
& "$oc\openconnect.exe" --version
Check "openconnect.exe --version (DLLs incompletas?)"

# ---------------------------------------------------------------- 3. montagem
Copy-Item -Recurse "$Build\pyi\VerkomVPN\*" $Stage
New-Item -ItemType Directory -Force "$Stage\service", "$Stage\licenses" | Out-Null
Copy-Item -Recurse "$Build\pyi\VerkomVPN-Service\*" "$Stage\service"
Copy-Item "$Build\wintun\wintun\LICENSE.txt" "$Stage\licenses\Wintun-LICENSE.txt"
if (Test-Path "$Root\LICENSE") { Copy-Item "$Root\LICENSE" "$Stage\licenses\VerkomVPN-LICENSE.txt" }
Set-Content "$Stage\licenses\OpenConnect.txt" @"
OpenConnect (https://www.infradead.org/openconnect/) - LGPL-2.1.
Binarios do instalador oficial do projeto (CI do GitLab) ou do MSYS2, sem modificacoes.
Codigo-fonte: https://gitlab.com/openconnect/openconnect
vpnc-script-win.js: https://gitlab.com/openconnect/vpnc-scripts (GPL-2.0)
"@

# ---------------------------------------------------------------- 4. autotestes
& "$Stage\service\VerkomVPN-Service.exe" --selftest
Check "autoteste do servico"
$env:QT_QPA_PLATFORM = "offscreen"
$p = Start-Process "$Stage\VerkomVPN.exe" -ArgumentList "--selftest" -Wait -PassThru
if ($p.ExitCode -ne 0) { throw "autoteste do app falhou (codigo $($p.ExitCode))" }
Remove-Item Env:QT_QPA_PLATFORM
Write-Host "autoteste do app ok"

if ($E2E) {
    # testa as duas formas de rodar o OpenConnect e mostra o log do servico
    $svc = "$Stage\service\VerkomVPN-Service.exe"
    $reg = "HKLM:\SOFTWARE\VerkomVPN"
    $results = @{}
    try {
        foreach ($kind in @("conpty", "pipe")) {
            New-Item -Force $reg | Out-Null
            Set-ItemProperty $reg -Name Runner -Value $kind
            & $svc --stop | Out-Null
            & $svc --install
            Check "instalacao do servico"
            python "$Root\packaging\windows\e2e_service.py" $kind
            $results[$kind] = ($LASTEXITCODE -eq 0)
        }
    } finally {
        & $svc --uninstall
        Remove-Item -Recurse -Force $reg -ErrorAction SilentlyContinue
        $log = Join-Path $env:ProgramData "VerkomVPN\service.log"
        if (Test-Path $log) { Write-Host "===== service.log ====="; Get-Content $log }
    }
    Write-Host ("e2e: conpty=" + $results["conpty"] + " pipe=" + $results["pipe"])
    if (-not $results["conpty"]) { throw "teste de ponta a ponta falhou com o ConPTY (padrao)" }
}

# ---------------------------------------------------------------- 5. instalador
$iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 nao encontrado (choco install innosetup)" }
& $iscc "/DAppVersion=$Version" "/DStageDir=$Stage" "/DOutputDir=$Dist" "$Root\packaging\windows\installer.iss"
Check "Inno Setup"
Copy-Item "$Dist\VerkomVPN-Setup-$Version.exe" "$Dist\VerkomVPN-Setup-latest.exe" -Force
Get-ChildItem $Dist
