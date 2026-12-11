# TechCast MVP: resumo final (spec 001)

Data: 2026-12-11. Branch atual: `fase-9-deploy`. Cadeia de branches: `fase-6-pipeline-e-agendamento` → `fase-7-distribuicao` → `fase-8-interface-web` → `fase-9-deploy`, cada uma criada a partir da anterior. Nenhuma foi mergeada; o planejamento (spec e decisões 36 a 46) já está na `main` (PR #8).

Suíte: `uv run pytest` com 474 passando e 4 testes `live` fora da suíte padrão. `ruff check` e `ruff format --check` limpos.

## O que o MVP entrega hoje

- Coleta diária (23h) de 18 feeds RSS, com URL, veículo, data e resumo gravados em `news_items`, e pré-filtro sem LLM até 450 notícias.
- Episódio semanal (segunda, 6h, `America/Sao_Paulo`), criado uma vez por semana ISO (`UNIQUE` de `period_key`), com pipeline por etapas, status gravado antes e depois de cada uma, retomada da etapa que falhou e trava por episódio.
- Roteiro com Gemini (curadoria e texto, validado por Pydantic, com fontes) e áudio com edge-tts (voz Thalita) e ffmpeg, com limites de tamanho.
- Distribuição por Telegram (vínculo por `/start <token>` com polling) e feed RSS de podcast em `/feed.xml`, com o MP3 em `/audio/{key}` (com suporte a `Range`).
- Web: cadastro público, histórico `/episodios` com player, login do admin com senha de ambiente, detalhe do episódio (roteiro, pautas, fontes e entregas), reprocessamento e episódio manual só pelo admin.
- CLI `techcast` (`episode run`, `--manual`, `retry`, `resume`; `news collect`).
- Deploy preparado (Dockerfile, compose com Caddy, backup diário do SQLite). Não validado ainda: não há Docker nesta máquina.

## Fases e status

| Fase | Entrega (resumo) | Status |
|---|---|---|
| 0 a 4 | Fundação, spikes (feeds, Gemini, TTS), modelos e migrations, pesquisa RSS, curadoria e roteiro com Gemini. Histórico em `LEGADO.md` | concluídas |
| 5 | Áudio: `split_text`, `EdgeTTSProvider` com novas tentativas, `FallbackTTSProvider`, montagem com ffmpeg, `LocalAudioStorage`, `run_synthesis`. Teste `live` em 2026-12-10: MP3 de 13,0 min e 5,9 MB | concluída |
| 6 | Pipeline e agendamento: `run_research`, `run_distribution`, trava por arquivo, `run_episode` com commit por etapa e rede de segurança, `log_context`, CLI, APScheduler no lifespan. Revisão aprovada (340 testes na 2ª rodada) | implementada, aguarda aceite e teste `live` (critério 16) |
| 7 | Distribuição: `TelegramDistributor`, legenda até 1024 caracteres, vínculo por polling, feed RSS, `/audio/{key}` com `HEAD` e `Range`. Revisão aprovada (407 testes) | implementada, aguarda teste `live` com 2 usuários e validador de podcast |
| 8 | Interface web: cadastro, histórico, admin com login, proteção contra força bruta e CSRF por `Origin`, htmx vendorizado. Revisão aprovada (474 testes) | implementada, aguarda aceite do dono navegando |
| 9 | Deploy: Dockerfile multi-stage, compose com app e Caddy, backup por `scripts/backup_db.py`, `docs/DEPLOY.md`, DuckDNS. Revisão aprovada com ressalvas (nada validado sem Docker e VM) | arquivos prontos; depende das ações do dono |

## Decisões 47 a 71

Coluna "Quem decidiu" copiada do registro da spec. **Negrito** = decisão de agente com autorização do dono, para revisão. "Sem aval" = decisão de agente que a spec não registra como aprovada pelo dono.

### Áudio e armazenamento

| # | Decisão | Quem decidiu |
|---|---|---|
| 47 | `Episode.audio_path` guarda a key do storage, não o caminho completo | humano |
| 48 | `LocalAudioStorage.save` devolve a key (sem aval) | agente (implementador) |

### Agendamento, coleta e pipeline

| # | Decisão | Quem decidiu |
|---|---|---|
| 49 | Catch-up do job semanal na subida (até 3600 s de atraso) | **agente (orquestrador, autorizado pelo dono)** |
| 50 | `retry_and_run_episode` faz retry e execução dentro da mesma trava (sem aval) | agente (orquestrador + implementador) |
| 51 | CLI ganha `episode resume <id>` | **agente (orquestrador, autorizado pelo dono)** |
| 52 | Coleta monta só a fonte (sem LLM); `collect_news` com `ON CONFLICT DO NOTHING` (sem aval) | agente (orquestrador + implementador) |
| 53 | `select_candidates` com `coverage_threshold` opcional (sem aval) | agente (implementador) |
| 55 | `edge-tts` movido para as dependências do pacote (sem aval) | agente (orquestrador) |

### Logs, Telegram e feed

| # | Decisão | Quem decidiu |
|---|---|---|
| 54 | Logs da CLI no stderr; chat ID trocado por `[chat]` nos erros e logs (sem aval) | agente (implementador) |
| 56 | Filtro no logger `httpx` que descarta a URL com o token do bot (sem aval) | agente (implementador) |
| 57 | `episode_sources` público, reaproveitado pelo feed (sem aval) | agente (implementador) |
| 58 | Feed omite item cujo MP3 sumiu; remove caracteres inválidos em XML 1.0 (sem aval) | agente (implementador + revisor) |
| 59 | `HEAD` em `/feed.xml` e `/audio/{key}`; só `*.mp3` é servido | **agente (orquestrador, autorizado pelo dono)** |
| 60 | Poller avança o offset só depois de processar o update | **agente (orquestrador, autorizado pelo dono)** |

### Web e segurança

| # | Decisão | Quem decidiu |
|---|---|---|
| 61 | `create_app(settings)` e `web/deps.py` com dependências trocáveis nos testes (sem aval) | agente (escritor-de-testes + implementador) |
| 62 | htmx 2.0.4 vendorizado em `web/static` (sem aval) | agente (implementador) |
| 63 | E-mail por regex, sem `email-validator`; sem `TELEGRAM_BOT_USERNAME` o cadastro responde 503 (sem aval) | agente (implementador) |
| 64 | Só links `http(s)`: descartados na coleta e filtro `safe_url` nos templates | **agente (orquestrador, autorizado pelo dono)** |
| 65 | Episódio manual: 409 se já há um manual em andamento; checagem sob `threading.Lock` | **agente (orquestrador, autorizado pelo dono)** |
| 66 | Limite de 5 falhas de login em 5 min (429); mínimo de 12 e 32 caracteres para as senhas; checagem de `Origin`/`Referer` | **agente (orquestrador, autorizado pelo dono)** |
| 67 | Risco aceito: "e-mail já cadastrado" revela que o endereço existe | **agente (orquestrador, autorizado pelo dono)** |
| 68 | `/episodios` omite o player sem MP3; RF02 (pausar) fica parcial, sem tela (sem aval) | agente (implementador) |

### Deploy

| # | Decisão | Quem decidiu |
|---|---|---|
| 69 | Backup por `scripts/backup_db.py` com cron do host, 7 cópias (sem aval; sem ADR) | agente (implementador) |
| 70 | Imagem `python:3.12-slim-bookworm`, UID/GID por build arg, uvicorn com `--proxy-headers`, compose força as variáveis de caminho (sem aval; sem ADR) | agente (implementador + revisor) |
| 71 | DNS: subdomínio gratuito DuckDNS | **agente (orquestrador, autorizado pelo dono)** |

Decisões de agente sem aval explícito registrado (revisar com o dono): 48, 50, 52, 53, 54, 55, 56, 57, 58, 61, 62, 63, 68, 69, 70. As de arquitetura (69 e 70) ainda não têm ADR; o `.claude/CLAUDE.md` pede ADR para decisão de arquitetura aprovada.

## Desvios de escopo e pendências

**Ações do dono (Fase 9, `docs/DEPLOY.md`)**

- [ ] Criar a conta Oracle com cartão, o alerta de orçamento de US$ 1 e a VM A1. Se aparecer "Out of host capacity", parar e voltar ao `/planejar` (critério da spec).
- [ ] Liberar 80 e 443 na security list e no `iptables` da VM; instalar Docker.
- [ ] Criar o subdomínio DuckDNS, apontar para o IP da VM e configurar o cron de atualização.
- [ ] Preencher o `.env` de produção (`TECHCAST_DOMAIN`, `APP_UID`/`APP_GID`, `PUBLIC_BASE_URL` em https, `ADMIN_PASSWORD`, `SESSION_SECRET`, chaves).
- [ ] Validar o build da imagem em arm64 (não feito: sem Docker na máquina). Conferir `docker run --rm techcast:latest ls /app/.venv/lib/python3.12/site-packages/techcast/web` e o `zoneinfo` do `America/Sao_Paulo`.
- [ ] `docker compose up -d --build`: conferir HTTPS, `/feed.xml`, login e POST do admin, e o reinício da VM (`restart: unless-stopped`, dados em `./data`).
- [ ] Instalar o cron do backup, testar uma restauração e copiar os backups para fora da VM.
- [ ] Cadastrar o feed no Spotify for Creators (RSS por URL; o podcast fica público).
- [ ] Conferir "conferir" do `docs/FEASIBILITY.md`: custo do IP público reservado na Oracle (hoje o plano é IP efêmero, não confirmado como gratuito), limites do DuckDNS e do Let's Encrypt. Completar o registro.
- [ ] Confirmar que o episódio da semana seguinte é gerado e entregue sem ação manual (critério da spec).

**Testes manuais com serviços reais**

- [ ] Fase 6, critério 16: `uv run pytest -m live tests/test_pipeline_live.py -s` (ou `uv run techcast episode run --manual` com o Telegram desligado). Esperado: episódio `published` com MP3 e tokens de entrada da curadoria registrados no relatório (perto de 40 mil).
- [ ] Fase 7: o episódio chega ao Telegram de pelo menos dois usuários de teste; o `/feed.xml` passa num validador de podcast.
- [ ] Fase 8: aceite do dono navegando (cadastro, admin, reprocessar, `/episodios`).

**Produto e código (não bloqueiam o aceite; nada foi alterado no código nesta etapa)**

- RF02 (pausar recebimento): só existe `is_paused` no banco, sem tela (decisão 68). Fica como ⚠️ em `PROJECT.md`.
- Fase 8, corrida na criação do episódio manual: o check e o `create_manual_episode` não são atômicos (recomendação da revisão; sugestão de `threading.Lock` de módulo, já que há um processo só).
- Fase 8, testes não cobertos: retry de episódio que não está `failed` e erro de `itsdangerous` ausente.
- Fase 7, teste não cobrindo o plural "… e mais 1 fontes" (singular).
- Fase 9, opcionais da revisão: `scripts/backup_db.py` deixa o `.tmp` para trás quando o `integrity_check` falha; `groupadd --gid` quebra se o GID do host já existir na imagem (improvável com 1000 ou 1001).
- Fase 9, compose: o app não publica porta no host. Para testar localmente com Docker é preciso domínio com DNS e 80/443 (o README foi ajustado para isso). Se o dono quiser acesso local direto, é uma mudança no compose, a decidir.
- Decisões 69 e 70 sem ADR (ver acima).
- Decisões de agente sem aval registrado (lista acima).

**Desvios de escopo registrados na spec**

- Decisão 40: Piper fica fora do MVP (demanda futura). Limpeza de notícias antigas em `news_items` também fica fora (crescimento estimado de ~150 mil linhas por ano).
- Decisão 42 e 46: `AudioStorage.size` e `path` acrescentados; feed com `xml.etree` e um processo uvicorn só.
- Decisão 49: a spec original previa recuperação por disparo perdido. O APScheduler em memória não recupera sozinho, então foi adicionado o catch-up na subida.

## Como testar manualmente

Sem Docker:

```bash
uv sync
cp .env.example .env                       # preencha chaves e ADMIN_PASSWORD/SESSION_SECRET
uv run alembic upgrade head
uv run techcast episode run --manual --days 7   # ou com SCHEDULER_ENABLED=false
uv run fastapi dev src/techcast/web/app.py      # abra /, /episodios e /admin/login
```

Com Docker (exige domínio com DNS e 80/443): `docker compose up -d --build`, depois o passo a passo de `docs/DEPLOY.md`.

## Ordem sugerida de merge dos PRs

1. Abrir e mergear o PR da `fase-6-pipeline-e-agendamento` na `main`.
2. Trocar a base do PR da `fase-7-distribuicao` para a `main` (ou rebasear), e mergear.
3. Repetir para `fase-8-interface-web` e `fase-9-deploy`.

Motivo: cada branch contém a anterior. Com merge commit ou rebase, a diferença fica limitada à fase. Com squash, a base precisa ser trocada antes para evitar conflito. Os PRs são do dono.
