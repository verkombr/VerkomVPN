# Próximos passos

## Em andamento

- [ ] Assinatura do instalador do Windows pela SignPath Foundation: código
      pronto, falta o pedido e a aprovação ([guia](SIGNPATH.md)).
- [ ] Repositório apt: código pronto, falta criar a chave e ligar o Pages
      ([guia](APT-REPO.md)).

## Depois

- [ ] **Versão em Rust.** Reescrever o app (Linux e Windows) em Rust para ter
      um executável único, menor e sem Python. A lógica comum (`core.py`,
      `session.py`, `protocol.py`) e os testes atuais servem de especificação;
      o protocolo do serviço do Windows (JSON por linha no pipe) pode ser
      mantido para trocar uma parte por vez.
- [ ] **macOS.** OpenConnect via Homebrew ou embutido, túnel pelo `utun`, um
      helper privilegiado (`SMAppService`/launchd) no papel do serviço do
      Windows, senhas no Keychain, ícone na barra de menus. Precisa de conta de
      desenvolvedor Apple para assinar e notarizar.

## Ideias

- [ ] Pacotes RPM (Fedora) e Flatpak.
- [ ] Assinar também o desinstalador do Windows.
