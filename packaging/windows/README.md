# VerkomVPN para Windows (planejado)

O openfortivpn não tem versão para Windows. Caminho sugerido:

- **Cliente VPN**: [OpenConnect](https://www.infradead.org/openconnect/) com
  `--protocol=fortinet` (suporta FortiGate e 2FA), usando o driver
  [Wintun](https://www.wintun.net/).
- **Privilégios**: um serviço do Windows instalado pelo instalador, que recebe
  só host/porta/usuário/hash (mesma ideia do `verkomvpn-helper` do Linux).
- **Interface**: Python + Qt (PySide6) ou Tauri/Rust, com ícone na bandeja.
- **Senhas**: Windows Credential Manager (`keyring`).
- **Reaproveitar**: `src/verkomvpn/core.py` (config, importação do FortiClient,
  failover, fixação de certificado).
- **Instalador**: MSI (WiX) ou Inno Setup, gerado no GitHub Actions
  (`windows-latest`).

Contribuições são bem-vindas: abra uma issue antes para alinhar a abordagem.
