# Arquitetura

Desde a 1.0.0 o VerkomVPN é escrito em Rust. A versão Python (0.x) fica no
histórico do Git; o port seguiu [`RUST-PORT.md`](RUST-PORT.md).

```
VerkomVPN/
├── rust/                      workspace Cargo (Rust 1.97)
│   ├── core/                  lógica sem interface e sem plataforma
│   │   ├── session.rs         sessão: failover, senha uma vez só, token, encerrar
│   │   ├── failover.rs        decisão depois que o cliente VPN termina (pura)
│   │   ├── prompts.rs         reconhece pedidos de senha/token na saída do OpenConnect
│   │   ├── cert.rs            certificado do endereço: SHA-256, pin-sha256, fixação
│   │   ├── config.rs          config.json (600): conexões, certificados, preferências
│   │   ├── gateway.rs         validação de endereços (host:porta)
│   │   ├── forticlient.rs     importação: XML (UTF-8/UTF-16) e .reg do FortiClient
│   │   ├── updates.rs         Releases do GitHub + conferência do SHA256SUMS
│   │   ├── diagnostics.rs     texto de suporte sem dados sensíveis
│   │   ├── protocol.rs        mensagens app ↔ serviço (Windows), validadas
│   │   ├── servicecore.rs     núcleo do serviço privilegiado, sem Windows
│   │   └── theme.rs           paleta da marca (claro/escuro)
│   ├── app/                   o app (iced 0.14): janela, bandeja, notificações
│   │   ├── main.rs            janela (cabeçalho próprio), telas, menu, diálogos
│   │   ├── state.rs           estado da interface + ponte da sessão
│   │   ├── loop_.rs           eventos de outras threads e timers na thread da UI
│   │   ├── tray.rs            bandeja: ksni (Linux) e tray-icon (Windows)
│   │   ├── notify.rs          notificações: D-Bus (Linux) e toast (Windows)
│   │   ├── backend_linux.rs   pkexec + verkomvpn-helper num pty (ou sudo em dev)
│   │   ├── winclient.rs       Windows: sessão pelo pipe do serviço
│   │   ├── secrets.rs         senhas no chaveiro (Secret Service)
│   │   ├── winsecrets.rs      senhas no Gerenciador de Credenciais (+ DPAPI)
│   │   ├── fcreg.rs           Windows: conexões do FortiClient instalado (registro)
│   │   ├── autostart.rs       iniciar com o sistema (.desktop / chave Run)
│   │   ├── update.rs          baixar e instalar a versão nova
│   │   ├── single_instance.rs segundo app aberto → o primeiro mostra a janela
│   │   └── shots.rs           --screenshots (CI): fotos da janela nos dois temas
│   └── service-windows/       VerkomVPN-Service.exe (LocalSystem)
│       ├── pipe.rs            \\.\pipe\VerkomVPN com ACL (só usuários locais)
│       ├── server.rs          um app por vez; valida e repassa ao núcleo
│       ├── runner.rs          OpenConnect com stdin/stdout por pipes
│       └── scm.rs, svc.rs     registro e corpo do serviço
├── packaging/
│   ├── linux/             helper root (Python, autocontido), polkit, .desktop, debian/
│   ├── windows/           instalador (Inno Setup), testes e2e, SignPath
│   └── macos/             planejamento
├── assets/                logo e ícones (app + estados da bandeja)
├── scripts/               build-deb.sh, repositório apt, install.sh
├── tests/                 testes do helper e do repositório apt (Python)
└── .github/workflows/     CI: testes, .deb (amd64/arm64), instalador, Release, apt
```

## Fluxo de uma conexão

1. A sessão testa os endereços em sequência (TCP + TLS, 3 s cada) numa thread.
2. No primeiro que responde, confere o certificado fixado.
3. O backend inicia o OpenConnect: no Linux, `pkexec verkomvpn-helper …` num
   pty; no Windows, o serviço, pelo named pipe.
4. A sessão lê a saída: responde a senha uma vez só (uma segunda pergunta é
   senha recusada, para não bloquear a conta no FortiGate) e abre a janela de
   token quando o FortiGate pede.
5. "Configured as …" → conectado.
6. Quando o processo termina, `failover::decide_after_exit` diz se tenta o próximo
   endereço, reconecta, tenta de novo mais tarde ou encerra.

Para encerrar no Linux, o app só escreve no pty, o que funciona mesmo com o
cliente rodando como root:

- **conectado**: Ctrl+C → o cliente faz logout e restaura rotas/DNS; se não
  sair a tempo, segue para o passo abaixo;
- **autenticando / pedindo token**, ou depois do logout sem resposta:
  Ctrl+\ → o terminal gera SIGQUIT; o cliente ignora e o `verkomvpn-helper`,
  que supervisiona o cliente, manda SIGTERM e, após 3 s, SIGKILL;
- um watchdog libera a tela mesmo sem confirmação.

No Windows o app manda `stop` ao serviço, que faz o mesmo com o OpenConnect;
se o app fechar ou cair, o serviço derruba o túnel sozinho.

## Portando para outra plataforma

O `core` não depende de interface nem de sistema. Uma plataforma nova precisa
de um backend (como o túnel é iniciado com privilégios), do armazenamento de
senhas e do empacotamento em `packaging/<plataforma>/`. Veja os READMEs em
`packaging/`.
