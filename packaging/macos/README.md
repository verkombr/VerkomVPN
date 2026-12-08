# VerkomVPN para macOS (planejado)

- **Cliente VPN**: openfortivpn (`brew install openfortivpn`) ou OpenConnect.
- **Privilégios**: LaunchDaemon auxiliar instalado com `SMAppService`, que
  aceita só host/porta/usuário/hash (mesma ideia do `verkomvpn-helper` do Linux).
- **Interface**: barra de menus (rumps/PyObjC ou SwiftUI `MenuBarExtra`).
- **Senhas**: Keychain (`keyring`).
- **Reaproveitar**: `src/verkomvpn/core.py`.
- **Distribuição**: `.dmg` assinado e notarizado (exige conta Apple Developer).
