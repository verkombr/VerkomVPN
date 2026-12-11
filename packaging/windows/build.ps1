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
    [switch]$E2E,
    # all: tudo. app: so ate os autotestes (para assinar os .exe antes do instalador).
    # installer: so o instalador, a partir do que a etapa "app" deixou em build\windows\stage.
    [ValidateSet("all", "app", "installer")] [string]$Step = "all"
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

function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what falhou (codigo $LASTEXITCODE)" } }

if ($Step -ne "installer") {
if (Test-Path $Build) { Remove-Item -Recurse -Force $Build }
New-Item -ItemType Directory -Force $Build, $Stage, $Dist | Out-Null

# metadados dos .exe (nome do produto e versao; a SignPath confere)
$v4 = (@($Version -split "[^0-9]+" | Where-Object { $_ } | Select-Object -First 3) + @("0", "0", "0"))[0..3] -join ", "
$VersionFile = Join-Path $Build "version.txt"
Set-Content $VersionFile @"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($v4), prodvers=($v4)),
  kids=[StringFileInfo([StringTable('041604B0', [
    StringStruct('CompanyName', 'VerkomVPN'),
    StringStruct('FileDescription', 'VerkomVPN'),
    StringStruct('FileVersion', '$Version'),
    StringStruct('InternalName', 'VerkomVPN'),
    StringStruct('LegalCopyright', 'Apache-2.0'),
    StringStruct('ProductName', 'VerkomVPN'),
    StringStruct('ProductVersion', '$Version')])]),
    VarFileInfo([VarStruct('Translation', [0x0416, 1200])])]
)
"@

# ---------------------------------------------------------------- 1. app e servico
$pyi = @("--noconfirm", "--clean", "--distpath", "$Build\pyi", "--workpath", "$Build\work",
         "--specpath", "$Build\spec", "--paths", "$Root\src",
         "--icon", "$Root\assets\icons\verkomvpn.ico", "--version-file", $VersionFile)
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
    $msg = "$_"
    if ($msg.Length -gt 200) { $msg = $msg.Substring(0, 200) + "..." }
    Write-Host "instalador oficial indisponivel ($msg)"
}
if (-not $got) {
    # O link do GitLab cai com frequencia. Reaproveita o OpenConnect do ultimo
    # instalador publicado do VerkomVPN, conferido contra o SHA256SUMS da Release.
    try {
        if (-not (Get-Command gh -ErrorAction SilentlyContinue)) { throw "gh nao encontrado" }
        $prev = Join-Path $Build "previous-release"
        New-Item -ItemType Directory -Force $prev | Out-Null
        gh release download --repo verkombr/VerkomVPN -p "VerkomVPN-Setup-latest.exe" -p "SHA256SUMS" -D $prev --clobber
        Check "download da ultima Release"
        $sum = (Get-FileHash "$prev\VerkomVPN-Setup-latest.exe" -Algorithm SHA256).Hash.ToLower()
        $line = Get-Content "$prev\SHA256SUMS" | Where-Object { $_ -match "VerkomVPN-Setup-latest\.exe$" }
        if (-not $line -or ($line -split "\s+")[0].ToLower() -ne $sum) { throw "SHA-256 do instalador anterior nao confere" }
        # Instala em silencio numa pasta temporaria (a maquina do CI e descartavel),
        # copia a pasta do OpenConnect e desinstala. Ferramentas de extracao como o
        # innoextract nao abrem o formato do Inno Setup 6 recente.
        $x = Join-Path $Build "previous-install"
        # WaitForExit (e nao -Wait): -Wait esperaria tambem o app que o instalador abre no fim
        $p = Start-Process "$prev\VerkomVPN-Setup-latest.exe" -PassThru -ArgumentList `
            "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOICONS", "/DIR=`"$x`""
        if (-not $p.WaitForExit(300000)) { throw "instalador anterior nao terminou em 5 minutos" }
        Start-Sleep -Seconds 2
        & "$env:SystemRoot\System32\taskkill.exe" /IM VerkomVPN.exe /F 2>$null | Out-Null
        if ($p.ExitCode -ne 0) { throw "instalador anterior saiu com codigo $($p.ExitCode)" }
        $src = Join-Path $x "openconnect"
        if (-not (Test-Path "$src\openconnect.exe")) { throw "openconnect.exe nao esta no instalador anterior" }
        Copy-Item "$src\*" $oc -Recurse -Force
        # desinstala (o desinstalador se copia e volta na hora: espera o servico sumir)
        if (Test-Path "$x\unins000.exe") {
            Start-Process "$x\unins000.exe" -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" | Out-Null
        }
        for ($i = 0; $i -lt 60 -and ((Get-Service VerkomVPN -ErrorAction SilentlyContinue) -or (Test-Path "$x\unins000.exe")); $i++) {
            Start-Sleep -Seconds 1
        }
        if (Get-Service VerkomVPN -ErrorAction SilentlyContinue) { throw "servico do instalador anterior nao foi removido" }
        Write-Host "::warning::OpenConnect reaproveitado da ultima Release do VerkomVPN (fonte oficial indisponivel)"
        $got = $true
    } catch {
        Write-Host "ultima Release indisponivel ($_); tentando o MSYS2"
    }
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
$env:QT_QPA_FONTDIR = "$env:SystemRoot\Fonts"   # sem isso o modo offscreen nao acha as fontes
$env:VERKOMVPN_SCREENSHOTS = Join-Path $Dist "screenshots"
$env:VERKOMVPN_SELFTEST_LOG = Join-Path $Build "selftest-app.log"
$p = Start-Process "$Stage\VerkomVPN.exe" -ArgumentList "--selftest" -Wait -PassThru
if (Test-Path $env:VERKOMVPN_SELFTEST_LOG) { Get-Content $env:VERKOMVPN_SELFTEST_LOG }
if ($p.ExitCode -ne 0) { throw "autoteste do app falhou (codigo $($p.ExitCode))" }
Remove-Item Env:QT_QPA_PLATFORM, Env:QT_QPA_FONTDIR, Env:VERKOMVPN_SCREENSHOTS, Env:VERKOMVPN_SELFTEST_LOG
Write-Host "autoteste do app ok"

if ($E2E) {
    # testa as duas formas de rodar o OpenConnect e mostra o log do servico
    $svc = "$Stage\service\VerkomVPN-Service.exe"
    $reg = "HKLM:\SOFTWARE\VerkomVPN"
    $results = @{}
    try {
        foreach ($kind in @("pipe", "conpty")) {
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
    if (-not $results["pipe"]) { throw "teste de ponta a ponta falhou com pipes (padrao)" }
}

}  # fim da etapa "app"
if ($Step -eq "app") { Write-Host "etapa app pronta em $Stage"; exit 0 }

# ---------------------------------------------------------------- 5. instalador
if (-not (Test-Path "$Stage\VerkomVPN.exe")) { throw "rode antes com -Step app" }
New-Item -ItemType Directory -Force $Dist | Out-Null
$iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 nao encontrado (choco install innosetup)" }
& $iscc "/DAppVersion=$Version" "/DStageDir=$Stage" "/DOutputDir=$Dist" "$Root\packaging\windows\installer.iss"
Check "Inno Setup"
Copy-Item "$Dist\VerkomVPN-Setup-$Version.exe" "$Dist\VerkomVPN-Setup-latest.exe" -Force
Get-ChildItem $Dist
