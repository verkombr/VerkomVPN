# Segurança

## Modelo

Criar um túnel VPN exige root (interface `ppp`, rotas, DNS). O VerkomVPN separa
a interface, que roda como usuário comum, da única parte privilegiada:

```
VerkomVPN (usuário)
   └─ pkexec /usr/lib/verkomvpn/verkomvpn-helper HOST PORTA USUÁRIO SHA256
        └─ exec /usr/bin/openfortivpn HOST:PORTA -c /dev/null -u USUÁRIO
                 --trusted-cert SHA256 --pppd-accept-remote
```

- **O helper aceita apenas 4 argumentos validados** (host, porta, usuário e hash
  do certificado) e sempre monta o mesmo comando. Nenhuma opção do openfortivpn
  ou do pppd vem do usuário. Uma regra de `sudo` para o `openfortivpn`
  aceitaria `--pppd-plugin`, `-c arquivo` etc., o que equivale a liberar root.
- **Polkit**: membros do grupo `verkomvpn` na sessão local ativa usam o helper
  sem senha. Os demais precisam da senha de administrador.
- **Senha e token** passam pela entrada padrão (pty), nunca pela linha de
  comando, que qualquer processo pode ler em `ps`.
- **Senhas** ficam no chaveiro do sistema (libsecret). Se não houver chaveiro,
  nada é salvo.
- **Certificados**: o hash SHA-256 de cada gateway é fixado no primeiro uso. Se
  mudar, o app avisa antes de conectar. Confira o hash do primeiro uso (aparece
  no log) com o certificado do FortiGate.
- `~/.config/verkomvpn/config.json` tem permissão `600` e contém conexões e
  certificados, mas nenhuma senha.

## Reportar uma vulnerabilidade

Não abra issue pública. Use **Security → Report a vulnerability** no GitHub
(aviso privado) ou escreva para o mantenedor.
