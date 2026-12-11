# TechCast

Podcast gerado por IA sobre as principais notícias da área tech, toda semana, em português brasileiro.

## Requisitos

- Python 3.12 e [`uv`](https://docs.astral.sh/uv/)
- `ffmpeg` (com `ffprobe`), para montar o MP3 a partir da Fase 5: `sudo apt install ffmpeg`

O `ffmpeg` junta as partes do áudio num MP3 único. Sem ele, a etapa de áudio falha com `AudioAssemblyError`; se o binário não estiver no `PATH`, aponte `FFMPEG_BIN`. O TTS usa o `edge-tts` (licença LGPL-3.0, usado como biblioteca, sem modificá-la; sem chave de API, mas precisa de internet).

Variáveis de áudio (todas opcionais, padrões em `.env.example`): `TTS_PROVIDER`, `TTS_VOICE`, `TTS_MAX_CHARS`, `TTS_TIMEOUT`, `TTS_MAX_ATTEMPTS`, `TTS_RETRY_WAIT`, `AUDIO_BITRATE_KBPS`, `AUDIO_SAMPLE_RATE`, `AUDIO_SOFT_LIMIT_MB`, `AUDIO_HARD_LIMIT_MB`, `FFMPEG_BIN`, `AUDIO_DIR`. Teste com serviços reais: `uv run pytest -m live tests/test_audio_live.py -s`.

```bash
uv sync
cp .env.example .env        # preencha as chaves
uv run alembic upgrade head
uv run pytest
```

## Pipeline, agendamento e CLI (Fase 6)

O servidor (`uv run fastapi dev src/techcast/web/app.py`) liga um agendador (APScheduler, licença MIT) que, toda segunda às 6h (`America/Sao_Paulo`), cria o episódio da semana e roda o pipeline (pesquisa, roteiro, áudio, distribuição), e toda noite às 23h coleta notícias. Rode com **um só worker** do uvicorn, senão os jobs duplicam. A mesma execução pode ser feita à mão:

```bash
uv run techcast episode run                 # episódio da semana atual (se já existe, roda o existente)
uv run techcast episode run --manual --days 7   # episódio avulso dos últimos N dias
uv run techcast episode retry <id>          # reprocessa um episódio com falha, da etapa que falhou
uv run techcast episode resume <id>         # retoma um episódio parado numa etapa (processo morto) ou pending
uv run techcast news collect                # coleta avulsa de notícias (o mesmo do job diário)
```

A saída é uma linha com o id e o status final; o código de saída é 0 (`published`), 1 (`failed`) ou 2 (episódio ocupado por outra execução ou inexistente; o `argparse` também sai com 2 em argumento inválido, ex.: `--days 0`). Se o servidor estava desligado no horário semanal e volta em até 1 h, o job semanal roda na subida (o `UNIQUE` da semana impede duplicar). Os logs da CLI vão para o stderr. A CLI e os testes não ligam o agendador (`SCHEDULER_ENABLED=false` o desliga no servidor também). `Episode.audio_path` guarda a key do áudio (ex.: `techcast-2026-W47.mp3`), não o caminho completo.

Variáveis novas (padrões em `.env.example`): `SCHEDULER_ENABLED`, `SCHEDULE_DAY_OF_WEEK`, `SCHEDULE_HOUR`, `SCHEDULE_MINUTE`, `SCHEDULE_TIMEZONE`, `NEWS_COLLECT_ENABLED`, `NEWS_COLLECT_HOUR`, `NEWS_MAX_ITEMS`, `NEWS_COVERAGE_THRESHOLD`, `LOCKS_DIR`. Teste com serviços reais (manual): `uv run pytest -m live tests/test_pipeline_live.py -s`.

## Distribuição: Telegram e feed RSS (Fase 7)

**Criar o bot (uma vez):** no Telegram, converse com `@BotFather`, envie `/newbot`, escolha um nome e um username terminado em `bot`. O BotFather devolve o **token** (`TELEGRAM_BOT_TOKEN`, segredo: só no `.env`) e o username é o que aparece em `t.me/<username>` (`TELEGRAM_BOT_USERNAME`, sem `@`). Com o token definido, o servidor liga o job `telegram_link` (a cada `TELEGRAM_POLL_SECONDS`, padrão 60 s), que lê as mensagens do bot: quando o usuário abre `https://t.me/<username>?start=<token do convite>` e toca em "Iniciar", o chat é vinculado ao cadastro e o bot responde "Pronto!". Sem token, o Telegram fica desligado (aviso no log) e os episódios são publicados sem entregas.

**Feed RSS (Spotify e outros apps):** `GET /feed.xml` lista os episódios publicados e `GET /audio/<key>` serve os MP3 (com suporte a `Range`). Configure `PUBLIC_BASE_URL` (URL pública com HTTPS, sem barra final; vazio = o feed responde 503), `PODCAST_TITLE`, `PODCAST_DESCRIPTION`, `PODCAST_IMAGE_URL` (capa quadrada, JPG/PNG), `PODCAST_OWNER_NAME` e `PODCAST_OWNER_EMAIL` (**público no feed**: use um e-mail dedicado ao podcast). O cadastro do feed no Spotify fica para depois do deploy (Fase 9).

## Como o projeto é desenvolvido

O plano inteiro está numa spec só: [`docs/specs/001-mvp-podcast-semanal.md`](docs/specs/001-mvp-podcast-semanal.md). Ela é executada fase a fase pelo fluxo de agentes do Claude Code:

1. `/planejar 001 <o que decidir>`: fecha as decisões em aberto da spec, conversando com o dono.
2. `/executar docs/specs/001-mvp-podcast-semanal.md [fase N] [sem-pausas]`: testes, implementação, revisão, commit e push de cada fase.

Relatórios de cada fase em [`docs/relatorios/001/`](docs/relatorios/001/). Regras para os agentes em [`.claude/CLAUDE.md`](.claude/CLAUDE.md).

## Interface web e admin (Fase 8)

Páginas públicas: `/` (cadastro; o usuário recebe o link `t.me/<bot>?start=<token>`) e `/episodios` (histórico com player e fontes). O htmx 2.0.4 (licença 0BSD) está em `src/techcast/web/static/`, sem CDN.

**Entrar no admin:** defina no `.env` `ADMIN_PASSWORD` (a senha, com pelo menos 12 caracteres) e `SESSION_SECRET` (um segredo longo e aleatório, ex.: `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`), suba o servidor e abra `http://localhost:8000/admin/login`. `SESSION_SECRET` precisa ter pelo menos 32 caracteres; valores mais curtos impedem a aplicação de subir. Com qualquer um dos dois vazio o admin fica desligado (503). Depois de 5 senhas erradas em 5 minutos, o login responde 429 até a janela passar. No admin: lista de episódios com status e erro (atualiza sozinha enquanto algum roda), detalhe com roteiro, pautas, fontes e entregas, botão de reprocessar (episódio com falha) e de gerar episódio manual.

Variáveis novas: `ADMIN_PASSWORD`, `SESSION_SECRET`, `SESSION_MAX_AGE` (segundos, padrão 28800 = 8 h), `SESSION_HTTPS_ONLY` (`true` no deploy com HTTPS).

## Deploy (Fase 9)

Produção: VM ARM da Oracle Always Free com Docker Compose (app com um processo `uvicorn` + Caddy para o HTTPS), subdomínio DuckDNS e backup diário do SQLite (`scripts/backup_db.py`, 7 cópias em `data/backups/`). Passo a passo completo em [docs/DEPLOY.md](docs/DEPLOY.md). Com Docker instalado: preencha o `.env` (inclua `TECHCAST_DOMAIN`) e rode `docker compose up -d --build`. O app não publica porta no host: quem atende é o Caddy, que só emite o certificado com o domínio apontando para a máquina e as portas 80 e 443 abertas. Para testar a web sem Docker e sem domínio, use `uv run fastapi dev src/techcast/web/app.py`.

Variáveis do deploy: `TECHCAST_DOMAIN`, `APP_UID` e `APP_GID` (lidas só pelo compose); o compose também força `DATABASE_URL`, `AUDIO_DIR` e `LOCKS_DIR` em `/app/data` e `SESSION_HTTPS_ONLY=true`.
