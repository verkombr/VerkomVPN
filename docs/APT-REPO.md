# Repositório apt (GitHub Pages)

O repositório fica em `https://verkombr.github.io/VerkomVPN/apt`, sem custo
(GitHub Pages em repositório público). A cada tag `v*`, o CI monta os índices,
assina com a chave GPG do projeto e publica no Pages.

Só o `.deb` da versão mais nova fica no repositório. Versões anteriores continuam
nas Releases.

## Configuração (uma vez)

Rode no seu computador, dentro do clone do projeto.

### 1. Criar a chave de assinatura

A chave é criada numa pasta temporária, para não misturar com as suas chaves
pessoais. A chave **privada** vai para os segredos do GitHub e para um backup seu.
A **pública** vai para o projeto.

```bash
cd ~/projetos/VerkomVPN
export GNUPGHOME="$(mktemp -d)"
gpg --batch --passphrase '' --quick-gen-key "VerkomVPN apt <verkombr@users.noreply.github.com>" ed25519 sign never

# pública: vai dentro do .deb e no site
gpg --export "VerkomVPN apt" > packaging/linux/verkomvpn-archive-keyring.gpg

# privada: segredo do GitHub (o gh lê da entrada, nada fica no histórico)
gpg --armor --export-secret-keys "VerkomVPN apt" | gh secret set APT_SIGNING_KEY

# backup da privada: guarde fora do computador (cofre de senhas, pendrive) e apague daqui
gpg --armor --export-secret-keys "VerkomVPN apt" > ~/verkomvpn-apt-chave-PRIVADA.asc

gpg --fingerprint "VerkomVPN apt"   # anote a impressão digital
rm -rf "$GNUPGHOME"; unset GNUPGHOME
```

A chave não expira (`never`) de propósito: se expirasse, o `apt update` de todos
os usuários passaria a falhar no mesmo dia. Se um dia ela vazar, gere outra,
troque o arquivo e o segredo, e publique uma versão nova.

### 2. Ligar o GitHub Pages pelo Actions

```bash
gh api -X POST repos/verkombr/VerkomVPN/pages -f build_type=workflow
```

(ou **Settings → Pages → Source: GitHub Actions**). Se já estiver ligado, o
comando responde 409; pode ignorar.

### 3. Permitir publicar a partir das tags

O ambiente `github-pages` só aceita a branch principal por padrão. A publicação
roda nas tags `v*`, então libere as tags:

```bash
gh api -X POST repos/verkombr/VerkomVPN/environments/github-pages/deployment-branch-policies \
  -f name='v*' -f type=tag
```

Se o comando reclamar que o ambiente não existe, ligue o Pages (passo 2) e rode de
novo. Se reclamar da política, abra **Settings → Environments → github-pages →
Deployment branches and tags**, escolha **Selected branches and tags** e adicione
a regra de tag `v*`.

### 4. Ligar o job e publicar

```bash
gh variable set APT_REPO --body true
git add packaging/linux/verkomvpn-archive-keyring.gpg
git commit -m "Chave publica do repositorio apt"
git push
```

Na próxima tag, os jobs `apt-repo` e `apt-deploy` rodam depois da Release.

### 5. Conferir

```bash
curl -fsSI https://verkombr.github.io/VerkomVPN/apt/dists/stable/InRelease | head -1
```

Deve responder `HTTP/2 200`.

## Segurança

- O CI confere que a chave do segredo é a **mesma** do arquivo publicado no
  projeto antes de assinar, e verifica a assinatura gerada.
- O apt recusa o repositório se a assinatura não bater (`NO_PUBKEY`).
- O `.sources` usa `Signed-By`: a chave vale **só** para este repositório, e não
  para o sistema todo.
- O `.sources` é um *conffile*: se o usuário apagar, o dpkg não recria; o
  `apt purge verkomvpn` remove.
- Enquanto `packaging/linux/verkomvpn-archive-keyring.gpg` não existir no
  projeto, o `.deb` sai sem o repositório (como nas versões anteriores).
