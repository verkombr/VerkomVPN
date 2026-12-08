# Arquitetura

```
VerkomVPN/
├── src/verkomvpn/
│   ├── __init__.py        versão, nome e ID do app
│   ├── __main__.py        python -m verkomvpn → escolhe a interface da plataforma
│   ├── core.py            lógica independente de plataforma (só biblioteca padrão)
│   └── linux/
│       ├── app.py         janela GTK4, sessão de conexão, token, autostart
│       ├── tray.py        ícone na barra (StatusNotifierItem + dbusmenu via D-Bus)
│       ├── secrets.py     senhas no chaveiro (libsecret)
│       ├── backend.py     comando privilegiado (pkexec + helper, ou sudo em dev)
│       └── paths.py       caminhos de ícones e do helper
├── packaging/
│   ├── linux/             helper root, polkit, .desktop, lançador, metadados .deb
│   ├── windows/           planejamento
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
- teste de link + hash SHA-256 do certificado (`get_cert_sha256`) e fixação
  (`check_pin`);
- reconhecimento dos pedidos de senha/token na saída do cliente VPN;
- **decisão de failover** (`decide_after_exit`): função pura, coberta por testes.

## Fluxo de uma conexão (Linux)

1. `_probe` testa os links em sequência (TCP + TLS, 3 s cada) numa thread.
2. No primeiro que responde, confere o certificado fixado.
3. `backend.build_command` monta `pkexec helper …`; o processo roda num pty.
4. `_reader` lê a saída: responde a senha sozinho e abre a janela de token
   quando o FortiGate pede.
5. "Tunnel is up and running" → conectado.
6. Quando o processo termina, `decide_after_exit` diz se tenta o próximo link,
   reconecta, tenta de novo mais tarde ou encerra.

Para desconectar, o app escreve Ctrl+C e Enter no pty. Se o processo não sair,
manda SIGTERM e, por fim, fecha o pty (SIGHUP). Isso funciona mesmo com o
processo rodando como root.

## Portando para outra plataforma

Crie `src/verkomvpn/<plataforma>/` com a interface e o backend, reaproveite
`core.py` e adicione o empacotamento em `packaging/<plataforma>/`. O openfortivpn
só existe para Linux/macOS; no Windows o caminho provável é o
[OpenConnect](https://www.infradead.org/openconnect/) (`--protocol=fortinet`).
Veja os READMEs em `packaging/`.
