# Próximos passos

## Em andamento

- [ ] Assinatura do instalador do Windows pela SignPath Foundation: código
      pronto (os `.exe` já levam ícone e `ProductName` "VerkomVPN"), falta a
      aprovação ([guia](SIGNPATH.md)).

## Feito

- [x] **Versão em Rust** (1.0.0): app e serviço do Windows em Rust, um
      executável só; o helper root do Linux continua em Python, autocontido.
      Especificação: [RUST-PORT.md](RUST-PORT.md).
- [x] Repositório apt no GitHub Pages ([guia](APT-REPO.md)), agora com
      amd64 e arm64.

## Depois

- [ ] **macOS.** OpenConnect via Homebrew ou embutido, túnel pelo `utun`, um
      helper privilegiado (`SMAppService`/launchd) no papel do serviço do
      Windows, senhas no Keychain, ícone na barra de menus. O `rust/core` e o
      app (iced, tray-icon) já servem; precisa de conta de desenvolvedor Apple
      para assinar e notarizar.

## Ideias

- [ ] Pacotes RPM (Fedora) e Flatpak.
- [ ] Assinar também o desinstalador do Windows.
