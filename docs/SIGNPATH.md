# Assinatura do instalador do Windows (SignPath Foundation)

> **Situação (12/2026):** o primeiro pedido foi recusado. A SignPath Foundation
> só aprova projetos que já têm visibilidade pública (estrelas, forks,
> contribuidores, artigos ou discussões fora do GitHub). Dá para pedir de novo
> quando o projeto crescer, ou assinar pela SignPath paga com o mesmo CI. Até
> lá, o passo de assinatura fica desligado (a variável do passo 4 não existe)
> e as Releases saem sem assinatura, com o `SHA256SUMS`.

Com o instalador assinado, o Windows mostra **"Editor: SignPath Foundation"** em
vez de "Editor desconhecido", e o aviso do SmartScreen vai sumindo conforme o
instalador ganha reputação. É gratuito para projetos de código aberto.

O projeto já está pronto para o pedido: política de assinatura
([CODE_SIGNING_POLICY.md](../CODE_SIGNING_POLICY.md)), privacidade
([PRIVACY.md](../PRIVACY.md)) e aviso no instalador, metadados nos `.exe`,
desinstalador e o passo de assinatura no CI, que fica **desligado** até você
configurar o passo 4.

## 1. Antes de pedir

- [ ] Autenticação em dois fatores na conta do GitHub (`verkombr`) e em
      todos que têm acesso de escrita ao repositório.
- [ ] Repositório público, com licença Apache-2.0 (já está).
- [ ] Pelo menos uma versão publicada nas Releases (já está).
- [ ] **Confirme o uso pela empresa.** As regras pedem licença aberta sem
      licenciamento comercial duplo e sem partes proprietárias; não falam de
      projeto mantido por empresa. Se a Verkom for usar comercialmente, pergunte
      no próprio formulário. Se não aceitarem, a alternativa é um certificado
      pago (ou Azure Trusted Signing), e o passo do CI muda pouco.

## 2. Fazer o pedido

1. Abra <https://signpath.org/apply> e preencha. Use:
   - Projeto: VerkomVPN, `https://github.com/verkombr/VerkomVPN`
   - Página de download: `https://github.com/verkombr/VerkomVPN/releases`
   - Política de assinatura: `https://github.com/verkombr/VerkomVPN/blob/main/CODE_SIGNING_POLICY.md`
   - Sistema de build: GitHub Actions (máquinas do GitHub)
   - O que é assinado: `VerkomVPN.exe`, `VerkomVPN-Service.exe` e o
     instalador do Inno Setup. OpenConnect e Wintun vão sem assinatura nossa.
2. A análise leva alguns dias. Quando aprovarem, você recebe acesso à
   organização na SignPath.

## 3. Configurar na SignPath (depois da aprovação)

Em <https://app.signpath.io>:

1. **Projeto** com o slug `VerkomVPN`, ligado ao repositório do GitHub
   (Trusted Build System: GitHub.com).
2. **Configurações de artefato** (Artifact configurations), cada uma colando o
   XML do projeto:
   - slug `app`: [`packaging/windows/signpath/app.xml`](../packaging/windows/signpath/app.xml)
   - slug `installer`: [`packaging/windows/signpath/installer.xml`](../packaging/windows/signpath/installer.xml)
3. **Política de assinatura** com o slug `release-signing`, certificado de
   release e **aprovação manual** (você como aprovador).
4. Crie um usuário de CI com permissão de *submitter* nessa política e gere o
   **API token**.
5. Anote o **Organization ID** (aparece na URL e nas configurações da
   organização).

Se a SignPath sugerir outros slugs, troque também em `.github/workflows/ci.yml`
(job `windows`, `project-slug`, `signing-policy-slug`,
`artifact-configuration-slug`).

## 4. Ligar no GitHub

```bash
cd ~/projetos/VerkomVPN
gh secret set SIGNPATH_API_TOKEN           # cole o token quando pedir
gh variable set SIGNPATH_ORGANIZATION_ID --body "COLE-O-ID-AQUI"
```

## 5. Como fica cada versão

1. `git tag vX.Y.Z && git push --tags`
2. O CI gera os `.exe`, roda os testes e pede a assinatura. Você recebe um
   e-mail da SignPath: **aprove** (o CI espera até 1 hora).
3. O CI monta o instalador com os `.exe` assinados e pede a segunda assinatura
   (do instalador): **aprove** de novo.
4. O CI confere as duas assinaturas e publica na Release.

Commits na `main` sem tag continuam gerando o instalador **sem** assinatura,
para não gastar aprovações.

## Se precisar desligar

```bash
gh variable delete SIGNPATH_ORGANIZATION_ID
```
