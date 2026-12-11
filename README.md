# Finanças (finance-app)

App self-hosted de gestão financeira para um grupo familiar: finanças pessoais, da família e
das empresas no mesmo lugar, com isolamento rígido entre entidades. Substitui o MoneyWiz e as
planilhas de livro-caixa.

> **Fase 0 (fundação):** infraestrutura, modelo de dados, Row-Level Security, login com
> passkey, papéis, auditoria, PWA mínimo (contas), i18n e backup. Lançamentos, importação,
> cartões, relatórios e IA vêm nas próximas fases.

<p align="center">
  <img src="docs/img/login.png" width="260" alt="Tela de login com passkey">
  <img src="docs/img/contas.png" width="260" alt="Lista de contas da entidade Família">
</p>

## Requisitos

| Para | Precisa de |
|---|---|
| Subir o app (`make dev`) | Docker 24+ com Compose v2, `make`, portas 80 e 443 livres |
| Rodar testes e lint fora do Docker | Python 3.12 + [uv](https://docs.astral.sh/uv/), Node 22 |

## Subir localmente (M0)

```bash
make dev        # cria deploy/.env com segredos aleatórios, builda e sobe tudo (aguarda os healthchecks)
make ps         # todos os serviços devem aparecer como "healthy" (o migrate termina com "Exited (0)")
make trust      # exporta a CA local do Caddy para deploy/caddy-root.crt
```

Na primeira vez, o build compila o MinIO e o restic a partir do código-fonte, o que leva
alguns minutos.

**Confie na CA local** (uma vez só). Passkeys só funcionam em HTTPS válido:

- **macOS:** `sudo security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain deploy/caddy-root.crt`
- **Windows (PowerShell como admin):** `Import-Certificate -FilePath deploy\caddy-root.crt -CertStoreLocation Cert:\LocalMachine\Root`
- **Linux (Chrome/Chromium):** `certutil -d sql:$HOME/.pki/nssdb -A -t "C,," -n finapp-dev -i deploy/caddy-root.crt`
- **Firefox:** Configurações → Privacidade e Segurança → Certificados → Importar.

Depois disso:

```bash
curl --cacert deploy/caddy-root.crt https://financas.localhost/healthz   # {"status":"ok"}
```

`*.localhost` aponta para a própria máquina nos navegadores e no curl, então não é preciso
mexer no `/etc/hosts`.

## Entrar com passkey (M1)

```bash
make seed       # carrega o "Grupo Hitomi" fictício e imprime um link de cadastro por pessoa
```

1. Abra o link do Wagner (`https://financas.localhost/invite/inv_...`) no navegador.
2. Clique em **Criar passkey e entrar** e confirme com biometria ou PIN.
3. O seletor do topo mostra **só** PF Wagner, Família, Hitomi Growth e Hitomi Beauty. A PF
   Renata não aparece.
4. Clique em **Sair** e depois em **Entrar com passkey**: o login é feito sem senha.
5. Repita com o link da Renata em outro navegador ou perfil: ela não vê a PF Wagner.

Para gerar um novo link (por exemplo, se a passkey se perdeu):
`make invite EMAIL=wagner@example.test`. Não existe cadastro aberto: pessoas novas entram
por convite do responsável pela entidade (`POST /api/entities/{id}/invitations`).

Os dados do seed são **fictícios** (e-mails `@example.test`, saldos inventados). Nunca
coloque dados financeiros reais no repositório.

## Testes

```bash
make install         # dependências de backend (uv) e frontend (npm)
make check           # lint + tipos + todos os testes (backend usa testcontainers: precisa do Docker)
make test-isolation  # só os testes de isolamento RLS (critério de aceite da fase)
```

Para usar um Postgres 16 já existente em vez do testcontainers, defina
`TEST_DATABASE_URL=postgresql://postgres:senha@localhost:5432/postgres` (precisa ser
superusuário de um servidor descartável).

O CI (`.github/workflows/ci.yml`) roda em cada push: lint, tipos e testes do backend e do
frontend, checagem de chaves de tradução, varredura Trivy, subida da stack completa com HTTPS
(M0) e um ciclo de backup + restauração. Tags `v*` publicam imagens multi-arch (amd64/arm64)
no GHCR (`release.yml`).

## Backup e restauração

Os backups usam `pg_dump` e vão para um repositório **restic cifrado** num storage S3. Por
padrão é o MinIO local; em produção, aponte `RESTIC_REPOSITORY` para um bucket fora do
servidor.

```bash
make backup          # um backup agora
make backup-up       # serviço que faz backup a cada BACKUP_INTERVAL_HOURS (padrão 24h)
make restore-check   # restaura o último backup num banco descartável, compara contagens e apaga
```

Restaurar de verdade (desastre):

```bash
# 1. crie um banco vazio e restaure nele (o script recusa sobrescrever o banco em uso)
docker compose --env-file deploy/.env -f deploy/compose.yaml --profile ops run --rm --no-deps \
  -e PGUSER=postgres -e PGPASSWORD=<POSTGRES_PASSWORD> backup \
  sh -c 'psql -d postgres -c "CREATE DATABASE finance_restored" && restore.sh finance_restored latest'
# 2. confira os dados; depois aponte FINAPP_DATABASE_URL/FINAPP_MIGRATIONS_DATABASE_URL para ele
```

**Guarde o `RESTIC_PASSWORD` fora do servidor** (num gerenciador de senhas). Sem ele, não
há como restaurar.

## Comandos

`make help` lista tudo. Os principais:

| Comando | O que faz |
|---|---|
| `make dev` / `make down` / `make logs` | sobe, derruba e acompanha a stack |
| `make migrate` | aplica as migrações (role `finance_owner`) |
| `make seed` / `make invite EMAIL=...` | dados fictícios e links de cadastro de passkey |
| `make check` / `make fmt` | qualidade completa e formatação automática |

## Estrutura

```
backend/    FastAPI + SQLAlchemy + Alembic (migrações e políticas RLS em migrations/sql/)
frontend/   React + Vite + TS, PWA; catálogos em src/locales/
deploy/     compose.yaml, compose.dev.yaml, Caddy, MinIO, backup, roles do Postgres
docs/       ADRs (docs/decisions/) e imagens
```

## Segurança, em resumo

- A API conecta como `finance_api` (sem `BYPASSRLS`). Em cada transação, ela define o ator
  com `SET LOCAL`, e as políticas RLS filtram por membership, papel e conta liberada.
- O RBAC na API é a primeira camada e a RLS é a segunda. Quem não é membro recebe 404, sem
  descobrir que a entidade existe.
- Passkey com verificação do usuário obrigatória. O TOTP é opcional, de reserva. A sessão fica
  em cookie `HttpOnly; Secure; SameSite=Strict`, há checagem de Origin, rate limit e bloqueio
  após 5 falhas.
- Toda escrita vai para o `audit_log` append-only, inclusive para o dono do banco.
- Containers rodam como non-root, com filesystem read-only e sem capabilities extras.
  Postgres e MinIO ficam numa rede interna, sem portas expostas.

Detalhes e motivos: [docs/decisions/](docs/decisions/).

## Produção (resumo)

1. Defina `FINAPP_DOMAIN` (ex.: `financas.seudominio.com.br`) e `CADDY_TLS=seu@email` no
   `deploy/.env`. O Caddy emite o certificado sozinho.
2. **Escolha o domínio antes de cadastrar passkeys:** se ele mudar, todas precisam ser
   recriadas.
3. Use `docker compose --env-file deploy/.env -f deploy/compose.yaml up -d` (sem o arquivo de
   dev) e `make backup-up` com um `RESTIC_REPOSITORY` fora do servidor.
4. O seed de exemplo se recusa a rodar fora de `dev`. Ainda não existe um comando de
   bootstrap para o primeiro usuário real em produção: ele está pendente para a Fase 1.
