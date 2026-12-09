; Instalador do VerkomVPN para Windows (Inno Setup 6).
; Gerado por packaging\windows\build.ps1:
;   ISCC /DAppVersion=x.y.z /DStageDir=... /DOutputDir=... installer.iss

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef StageDir
  #define StageDir "..\..\build\windows\stage"
#endif
#ifndef OutputDir
  #define OutputDir "..\..\dist"
#endif

[Setup]
AppId={{8F1C2E5A-6B3D-4C7E-9A21-5D0B7E3F4A90}
AppName=VerkomVPN
AppVersion={#AppVersion}
AppVerName=VerkomVPN {#AppVersion}
AppPublisher=Verkom
AppPublisherURL=https://github.com/verkombr/VerkomVPN
DefaultDirName={autopf}\VerkomVPN
DefaultGroupName=VerkomVPN
DisableProgramGroupPage=yes
DisableDirPage=auto
OutputDir={#OutputDir}
OutputBaseFilename=VerkomVPN-Setup-{#AppVersion}
SetupIconFile=..\..\assets\icons\verkomvpn.ico
UninstallDisplayIcon={app}\VerkomVPN.exe
UninstallDisplayName=VerkomVPN
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; Windows 10 1809+ (ConPTY)
MinVersion=10.0.17763
CloseApplications=no
; aviso de privacidade (consulta de atualizacoes ao GitHub)
InfoBeforeFile=privacidade.txt

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na área de trabalho"; Flags: unchecked
Name: "autoupdate"; Description: "Verificar atualizações automaticamente (consulta o GitHub)"

[Registry]
; padrao da maquina para "verificar atualizacoes"; cada usuario pode mudar no menu do app
Root: HKLM; Subkey: "SOFTWARE\VerkomVPN"; ValueType: dword; ValueName: "CheckUpdates"; \
    ValueData: 1; Tasks: autoupdate; Flags: uninsdeletevalue
Root: HKLM; Subkey: "SOFTWARE\VerkomVPN"; ValueType: dword; ValueName: "CheckUpdates"; \
    ValueData: 0; Tasks: not autoupdate; Flags: uninsdeletevalue

[Files]
Source: "{#StageDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\VerkomVPN"; Filename: "{app}\VerkomVPN.exe"
Name: "{autodesktop}\VerkomVPN"; Filename: "{app}\VerkomVPN.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\service\VerkomVPN-Service.exe"; Parameters: "--install"; \
    StatusMsg: "Registrando o serviço VerkomVPN..."; Flags: runhidden waituntilterminated
; sem skipifsilent: depois de uma atualizacao silenciosa (pelo proprio app), ele reabre
Filename: "{app}\VerkomVPN.exe"; Description: "Abrir o VerkomVPN"; \
    Flags: nowait postinstall runasoriginaluser

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/IM VerkomVPN.exe /F"; \
    Flags: runhidden waituntilterminated; RunOnceId: "FecharApp"
Filename: "{app}\service\VerkomVPN-Service.exe"; Parameters: "--uninstall"; \
    Flags: runhidden waituntilterminated; RunOnceId: "RemoverServico"

[Code]
// Atualizacao: fecha o app e para o servico antes de trocar os arquivos.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
  Svc: String;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/IM VerkomVPN.exe /F', '', SW_HIDE,
       ewWaitUntilTerminated, ResultCode);
  Svc := ExpandConstant('{app}\service\VerkomVPN-Service.exe');
  if FileExists(Svc) then
    Exec(Svc, '--stop', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Result := '';
end;
