# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/);
versões seguem [SemVer](https://semver.org/lang/pt-BR/).

## [0.1.0] - 2026-12-08

### Adicionado
- Interface GTK4 com lista de conexões, busca e log.
- Failover sequencial entre links, com troca automática antes da autenticação.
- Token 2FA em janela, só quando o FortiGate pede; cancelar encerra na hora.
- Conexão persistente com reconexão automática.
- Conexões editáveis e importação do backup do FortiClient.
- Senhas no chaveiro do sistema; certificados fixados por gateway.
- Ícone na barra superior com estado (desconectado, conectando, conectado).
- Iniciar com o sistema, minimizado na barra.
- Helper root restrito via polkit (grupo `verkomvpn`), no lugar de regra sudo.
- Pacote `.deb` e CI no GitHub Actions.
