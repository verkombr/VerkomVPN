# Empacotamento Windows

O CI (`.github/workflows/ci.yml`, job `windows`) gera `dist/VerkomVPN-Setup-<versão>.exe`
com `build.ps1`:

1. **PyInstaller**: `VerkomVPN.exe` (app Qt) e `VerkomVPN-Service.exe` (serviço).
2. **OpenConnect** do instalador oficial gerado pelo CI do projeto
   ([packages.html](https://www.infradead.org/openconnect/packages.html)), aberto
   com 7-Zip; se estiver indisponível, do MSYS2 (UCRT64/MINGW64,
   `collect-openconnect.sh`). O hash do instalador usado fica no log. Junto vão o
   `vpnc-script-win.js` e o **Wintun** oficial (DLL assinada, conferida pelo
   SHA-256 publicado em wintun.net).
3. **Autotestes**: o app monta a janela sem tela; o serviço testa o pipe e o ConPTY.
4. **Teste de ponta a ponta** (`e2e_service.py`, opção `-E2E`): instala o serviço,
   faz ping, confirma que opções maliciosas são recusadas e roda o OpenConnect
   como SYSTEM no ConPTY.
5. **Inno Setup** (`installer.iss`): instalador em português que registra o
   serviço, cria os atalhos e, ao desinstalar, remove o serviço.

Layout instalado (`C:\Program Files\VerkomVPN`):

```
VerkomVPN.exe + _internal\      app
service\VerkomVPN-Service.exe   serviço (LocalSystem, início automático)
openconnect\                    openconnect.exe, DLLs, vpnc-script-win.js, wintun.dll
licenses\                       licenças de terceiros
```

Gerar localmente (PowerShell 7, num Windows com Python 3.12, 7-Zip e Inno Setup 6):

```powershell
pip install pyside6 pywin32 pywinpty pyinstaller
.\packaging\windows\build.ps1
```

## Próximos passos

- Assinatura de código (remove o aviso do SmartScreen).
- Conferir a identidade do servidor do pipe no app.
- Porte para Rust (app e serviço menores).
