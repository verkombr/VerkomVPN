# Empacotamento Windows

O CI (`.github/workflows/ci.yml`, job `windows`) gera
`dist/VerkomVPN-Setup-<versão>.exe`:

1. **Rust (MSVC)**: `VerkomVPN.exe` (app) e `VerkomVPN-Service.exe` (serviço),
   com ícone e informações de versão embutidos (`build.rs`; o SignPath confere
   o `ProductName`).
2. **OpenConnect** do instalador oficial gerado pelo CI do projeto
   ([packages.html](https://www.infradead.org/openconnect/packages.html)), aberto
   com 7-Zip; se estiver indisponível, da última Release do VerkomVPN ou do
   MSYS2 (`collect-openconnect.sh`). O hash do instalador usado fica no log.
   Junto vão o `vpnc-script-win.js` e o **Wintun** oficial (DLL assinada,
   conferida pelo SHA-256 publicado em wintun.net).
3. **Autoteste e ponta a ponta**: `--selftest` do serviço; `e2e_service.py`
   instala o serviço e confirma que opções maliciosas são recusadas;
   `e2e_app.py` conecta o app de verdade num FortiGate falso pelo serviço.
4. **Inno Setup** (`installer.iss`): instalador em português que registra o
   serviço, cria os atalhos (com o ID do app, exigido pelas notificações) e,
   ao desinstalar, remove o serviço.
5. **Atualização por cima**: o CI instala a Release anterior, cria conexão,
   senha e "Iniciar com o sistema", instala a versão nova por cima e confere
   que tudo continua valendo.

Layout instalado (`C:\Program Files\VerkomVPN`), o mesmo da 0.x:

```
VerkomVPN.exe                   app
service\VerkomVPN-Service.exe   serviço (LocalSystem, início automático)
openconnect\                    openconnect.exe, DLLs, vpnc-script-win.js, wintun.dll
licenses\                       licenças de terceiros
```

## Próximos passos

- Assinatura de código (remove o aviso do SmartScreen): adiada. O pedido à
  SignPath Foundation foi recusado em 12/2026 por falta de visibilidade
  pública; o CI continua pronto ([docs/SIGNPATH.md](../../docs/SIGNPATH.md)).
