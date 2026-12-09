# Arquitetura

```
VerkomVPN/
├── src/verkomvpn/
│   ├── __init__.py        versão, nome e ID do app
│   ├── __main__.py        python -m verkomvpn → escolhe a interface da plataforma
│   ├── core.py            lógica independente de plataforma (só biblioteca padrão)
│   ├── session.py         sessão de conexão (failover, token, encerrar) sem interface
│   ├── protocol.py        mensagens app ↔ serviço (Windows) e validação
│   ├── servicecore.py     lógica do serviço privilegiado, sem Windows
│   ├── windows/
│   │   ├── app.py         janela Qt (PySide6), bandeja, token
│   │   ├── client.py      backend da sessão: fala com o serviço pelo pipe
│   │   ├── service.py     serviço do Windows + OpenConnect no ConPTY
│   │   ├── pipe.py        named pipe com I/O sobreposto e ACL
│   │   ├── secrets.py     Gerenciador de Credenciais
│   │   └── autostart.py   iniciar com o Windows
│   └── linux/
│       ├── app.py         janela GTK4, sessão de conexão, token, autostart
│       ├── tray.py        ícone na barra (StatusNotifierItem + dbusmenu via D-Bus)
│       ├── secrets.py     senhas no chaveiro (libsecret)
│       ├── backend.py     comando privilegiado (pkexec + helper, ou sudo em dev)
│       └── paths.py       caminhos de ícones e do helper
├── packaging/
│   ├── linux/             helper root, polkit, .desktop, lançador, metadados .deb
│   ├── windows/           build.ps1, instalador (Inno Setup), teste e2e do serviço
│   └── macos/             planejamento
├── assets/                logo e ícones (app + estados da barra)
├── scripts/build-deb.sh   monta o .deb com dpkg-deb
├── tests/                 testes do core e do helper
└── .github/workflows/     CI: testes, .deb e Release
```

## O que fica em `core.py`

Tudo o que uma versão Windows ou macOS também vai precisar:

- configuração (`Config`), com o caminho certo em cada sistema e permissão 600;
- importação do backup XML do FortiClient;
- validação e parsing de gateways (`host:porta`);
- teste de link (`get_server_cert`), hash do certificado nos formatos do
  openfortivpn (`cert_sha256`) e do OpenConnect (`cert_spki_pin`) e fixação
  (`check_pin`);
- motores (`ENGINES`, `Config.engine_for`);
- reconhecimento dos pedidos de senha/token na saída do cliente VPN;
- **decisão de failover** (`decide_after_exit`): função pura, coberta por testes.

## Fluxo de uma conexão (Linux)

1. `_probe` testa os links em sequência (TCP + TLS, 3 s cada) numa thread.
2. No primeiro que responde, confere o certificado fixado.
3. `backend.build_command` monta `pkexec helper …`; o processo roda num pty.
4. `_reader` lê a saída: responde a senha sozinho e abre a janela de token
   quando o FortiGate pede.
5. "Configured as …" (OpenConnect) ou "Tunnel is up and running"
   (openfortivpn) → conectado.
6. Quando o processo termina, `decide_after_exit` diz se tenta o próximo link,
   reconecta, tenta de novo mais tarde ou encerra.

Para encerrar, o app só escreve no pty, o que funciona mesmo com o cliente
rodando como root:

- **conectado**: Ctrl+C → o cliente faz logout e restaura rotas/DNS; se não
  sair em 6 s, segue para o passo abaixo;
- **autenticando / pedindo token**, ou depois do logout sem resposta:
  Ctrl+\ → o terminal gera SIGQUIT; o cliente ignora e o `verkomvpn-helper`,
  que supervisiona o cliente, manda SIGTERM e, após 3 s, SIGKILL;
- um watchdog libera a tela em 15 s mesmo sem confirmação.

`tests/test_stop_flow.py` cobre os três casos com um pty real.

## Portando para outra plataforma

Crie `src/verkomvpn/<plataforma>/` com a interface e o backend, reaproveite
`core.py` e adicione o empacotamento em `packaging/<plataforma>/`. O OpenConnect,
motor padrão no Linux, também existe para Windows e macOS, então o
reconhecimento de prompts e o formato de certificado já estão prontos.
Veja os READMEs em `packaging/`.
