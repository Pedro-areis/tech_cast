# Fase 9 (deploy): relatório do implementador

Só arquivos e documentação; nenhuma ação em serviço externo. Sem commit.

## Arquivos
Novos: `Dockerfile`, `.dockerignore`, `docker-compose.yml`, `deploy/Caddyfile`, `scripts/entrypoint.sh`, `scripts/backup_db.py`, `docs/DEPLOY.md`. Alterados: `README.md` (seção Deploy), `.env.example` (`TECHCAST_DOMAIN`, `APP_UID`, `APP_GID`), `docs/FEASIBILITY.md` (DuckDNS e Let's Encrypt, com "conferir" onde não há certeza).

## Decisões
- **Backup por script + cron do host** (não APScheduler): fica fora do pacote (sem teste de unidade obrigatório, nada novo no processo web), funciona mesmo com `SCHEDULER_ENABLED=false`, e só usa `sqlite3.Connection.backup` (stdlib, sem binário `sqlite3` na imagem). Grava em arquivo `.tmp` + `integrity_check` + rename; rodízio de 7. Testado à mão (9 execuções, ficaram 7, cópia legível). Alternativa: job no APScheduler (precisaria de testes e acoplaria backup ao processo da app). Sugerida para registro na spec.
- **Usuário do container com UID/GID por build arg** (`APP_UID`/`APP_GID`, padrão 1000) e `./data` como bind mount: a pasta precisa ser do mesmo UID (Oracle costuma usar 1001). Alternativa: named volume (some do alcance do `scp`/cron do host).
- **Compose força** `DATABASE_URL`, `AUDIO_DIR`, `LOCKS_DIR` e `SESSION_HTTPS_ONLY=true` por cima do `.env`; as mesmas variáveis têm ENV padrão no Dockerfile.
- Healthcheck com `python urllib` (a imagem slim não tem curl). Caddy espera o app `healthy`.
- `--no-access-log` no uvicorn (evita ruído; logs da app continuam no stdout). Sem `--workers` (decisão 46).
- Dockerfile não editável (`uv sync --no-editable`): o pacote vai para o venv copiado; `config/`, `migrations/` e `alembic.ini` são copiados à parte.

## Conceitos novos
- **Docker multi-stage:** um estágio `builder` (com `uv`) instala o venv; o estágio final copia só o venv. Imagem menor, sem ferramentas de build. Em `Dockerfile`.
- **Imagem multi-arch:** `python:3.12-slim`, a imagem do uv e `caddy:2` têm variantes arm64 e amd64; nada no Dockerfile cita arquitetura, então `docker build` na VM ARM gera arm64.
- **Camadas e cache:** copiar `pyproject.toml`/`uv.lock` e instalar dependências antes de copiar `src` reaproveita a camada quando só o código muda.
- **`.dockerignore`:** o que não entra no contexto do build (`.env`, `data/`, áudios), para não vazar segredo para a imagem.
- **Usuário sem root + UID:** se o processo for invadido, não é root; o UID precisa casar com o dono do bind mount.
- **Volumes:** bind mount `./data` (pasta do host, fica visível para backup) e named volumes `caddy_data`/`caddy_config` (gerenciados pelo Docker, guardam o certificado).
- **Docker Compose:** descreve os serviços, a rede interna (o Caddy fala com `app:8000` pelo nome), `env_file`, `environment` (precede o `.env`) e `restart: unless-stopped`.
- **Healthcheck e `depends_on: service_healthy`:** o Docker chama `/health` periodicamente e marca o contêiner `healthy`; o Caddy só sobe depois.
- **Reverse proxy e HTTPS automático (Caddy):** recebe 80/443, obtém e renova o certificado Let's Encrypt sozinho (desafio HTTP pela porta 80) e repassa ao app mantendo o `Host`, o que o CSRF da decisão 66 exige. `deploy/Caddyfile`.
- **Entrypoint com `exec`:** roda `alembic upgrade head` e troca o shell pelo `uvicorn` (PID 1 recebe o SIGTERM e o encerramento do lifespan roda).
- **Backup online do SQLite:** `Connection.backup` copia páginas com o banco em uso, de forma consistente (copiar o arquivo com `cp` durante escrita, em modo WAL, pode gerar cópia corrompida).

## Testes
`uv run pytest`: 474 passando, 4 deselecionados (live). `ruff check` e `ruff format --check` ok. YAML do compose parseado; `sh -n` no entrypoint (shellcheck não instalado).

## Não validado (o Docker não está instalado aqui)
Build da imagem (principalmente: templates e `static/` entram no pacote instalado com `--no-editable`; o `uv_build` inclui tudo sob `src/techcast`, mas conferir com `docker run --rm techcast:latest ls /app/.venv/lib/python3.12/site-packages/techcast/web`), `docker compose config`, healthcheck, ffmpeg na imagem, permissões do `./data`, emissão do certificado, o `iptables` e o cron.

## Ações do dono
1. Criar conta Oracle, alerta de orçamento de US$ 1 e a VM A1 (se "Out of host capacity": parar e voltar ao `/planejar`).
2. Liberar 80/443 na security list e no `iptables` da VM; instalar Docker.
3. Criar o subdomínio DuckDNS, apontar para o IP e configurar o cron de atualização.
4. Preencher o `.env` de produção (`TECHCAST_DOMAIN`, UID/GID, `PUBLIC_BASE_URL` https, `ADMIN_PASSWORD`, `SESSION_SECRET`, chaves).
5. `docker compose up -d --build`, conferir HTTPS, `/feed.xml`, admin (POST funcionando) e reboot.
6. Instalar o cron do backup e testar a restauração; copiar backups para fora da VM.
7. Cadastrar o feed no Spotify for Creators; conferir limites do DuckDNS e do Let's Encrypt e completar o `FEASIBILITY.md`.
8. Registrar na spec: decisão do backup (script + cron do host) e marcar os critérios de aceite após validar.

## Correções da revisão
- R1: entrypoint com `--proxy-headers --forwarded-allow-ips '*'`; confirmado que o compose usa só `expose` no app (sem `ports`), então só o Caddy o alcança.
- R2: runtime `python:3.12-slim-bookworm` (igual ao builder) e `tzdata` no apt (necessário ao `ZoneInfo`).
- R3: `logging: json-file` com `max-size 10m`/`max-file 3` nos dois serviços.
- R4: restauração no DEPLOY.md para o app, move banco, -wal e -shm para `data/antes-restore/` e copia só o backup (arquivo único), sem -wal/-shm antigos.
- R5: FEASIBILITY com IP efêmero x reservado (custo marcado "conferir"); DEPLOY recomenda IP efêmero + cron do DuckDNS, sem IP reservado.
