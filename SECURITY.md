# Segurança

## Modelo

Criar um túnel VPN exige root (interface `ppp`, rotas, DNS). O VerkomVPN separa
a interface, que roda como usuário comum, da única parte privilegiada:

```
VerkomVPN (usuário)
   └─ pkexec /usr/lib/verkomvpn/verkomvpn-helper MOTOR HOST PORTA USUÁRIO CERT
        │  (supervisor: encerra o cliente quando o app pede)
        ├─ openconnect --protocol=fortinet HOST:PORTA --user USUÁRIO
        │        --servercert pin-sha256:… --reconnect-timeout 30
        └─ openfortivpn HOST:PORTA -c /dev/null -u USUÁRIO
                 --trusted-cert SHA256 --pppd-accept-remote
```

O cliente VPN é executado com ambiente limpo (só `PATH` e `LANG`).

Para cancelar, o app (sem privilégios) escreve Ctrl+\ no terminal do cliente;
o terminal gera SIGQUIT, que o cliente ignora e o helper usa como ordem de
parada (SIGTERM e, após 3 s, SIGKILL). Desconectar uma VPN ativa usa Ctrl+C
primeiro, para o logout limpo restaurar rotas e DNS.

- **O helper aceita apenas 5 argumentos validados** (motor, host, porta,
  usuário e certificado no formato do motor) e sempre monta o mesmo comando.
  Nenhuma opção do cliente VPN vem do usuário. Uma regra de `sudo` para o
  `openconnect` ou o `openfortivpn` aceitaria `--script`, `--pppd-plugin`,
  `-c arquivo` etc., o que equivale a liberar root.
- **Polkit**: membros do grupo `verkomvpn` na sessão local ativa usam o helper
  sem senha. Os demais precisam da senha de administrador.
- **Senha e token** passam pela entrada padrão (pty), nunca pela linha de
  comando, que qualquer processo pode ler em `ps`.
- **Senhas** ficam no chaveiro do sistema (libsecret). Se não houver chaveiro,
  nada é salvo.
- **Certificados**: o certificado de cada gateway é fixado no primeiro uso
  (SHA-256 do certificado; o `pin-sha256` do OpenConnect sai do mesmo certificado). Se
  mudar, o app avisa antes de conectar. Confira o hash do primeiro uso (aparece
  no log) com o certificado do FortiGate.
- `~/.config/verkomvpn/config.json` tem permissão `600` e contém conexões e
  certificados, mas nenhuma senha.

## Reportar uma vulnerabilidade

Não abra issue pública. Use **Security → Report a vulnerability** no GitHub
(aviso privado) ou escreva para o mantenedor.
