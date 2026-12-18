# VerkomVPN para macOS (planejado)

- **Cliente VPN**: OpenConnect (`brew install openconnect`).
- **Privilégios**: LaunchDaemon auxiliar instalado com `SMAppService`, que
  aceita só host/porta/usuário/pin (mesma ideia do `verkomvpn-helper` do Linux).
- **Interface**: o mesmo app Rust (iced roda no macOS); bandeja pelo
  `tray-icon`, que já é usado no Windows.
- **Senhas**: Keychain.
- **Reaproveitar**: `rust/core` inteiro.
- **Distribuição**: `.dmg` assinado e notarizado (exige conta Apple Developer).
