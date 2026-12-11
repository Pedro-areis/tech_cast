# 001 — TechCast MVP: podcast semanal de notícias de tecnologia

Spec única do projeto: o plano de implementação inteiro, executado com `/executar`. Relatórios das fases em [`docs/relatorios/001/`](../relatorios/001/). Requisitos (RFxx) em [PROJECT.md](../PROJECT.md); custos e limites em [FEASIBILITY.md](../FEASIBILITY.md); decisões de arquitetura em [`docs/adr/`](../adr/).

## Estado da execução

Atualizado pelo orquestrador ao fim de cada fase (ver `.claude/CLAUDE.md`, "Troca de bastão").

| Fase | Nome | Status | Branch | Bloqueio |
|---|---|---|---|---|
| 0 | Fundação | ✅ concluída | `fase-0-fundacao` | — |
| 1 | Testes de viabilidade | ✅ concluída | `fase-1-spikes` | — |
| 2 | Modelo de dados | ✅ concluída | `fase-2-modelo-de-dados` (PR #2) | — |
| 3 | Pesquisa de notícias | ✅ concluída | `fase-3-pesquisa-de-noticias` (PR #3) | — |
| 4 | Curadoria e roteiro | 🟡 implementada, aguardando aceite | `fase-4-curadoria-e-roteiro` | aceite do dono (decisões 20 a 25) |
| 5 | Geração de áudio | ✅ concluída | `fase-5-geracao-de-audio` | — |
| 6 | Pipeline e agendamento | ⛔ bloqueada | — | D5, D9, P2 (pendências herdadas da Fase 5 no contrato) |
| 7 | Distribuição | ⛔ bloqueada | — | D3, P3 |
| 8 | Interface web | ⛔ bloqueada | — | D4, P4 |
| 9 | Deploy (extra) | ⛔ bloqueada | — | D7; exige ações manuais do dono |

Status: ✅ concluída · 🟡 implementada, aguardando aceite · 🔄 em execução · ⬜ pronta · ⛔ bloqueada por decisão em aberto

Fases 0 a 4 foram feitas antes do fluxo `/planejar` + `/executar`; o histórico delas está em [`docs/relatorios/001/LEGADO.md`](../relatorios/001/LEGADO.md).

## Contexto e objetivo

Gerar, toda semana e sem ação manual, um podcast de 10 a 15 minutos em português brasileiro com as principais notícias de tecnologia: coletar notícias de feeds RSS, usar um LLM para curadoria e roteiro, converter em áudio com TTS e distribuir o episódio aos usuários cadastrados. Custo recorrente zero. Detalhes do problema, público e requisitos em [PROJECT.md](../PROJECT.md).

O MVP está pronto quando: o episódio da semana é gerado no horário agendado, chega aos usuários pelo canal escolhido (D3), aparece no histórico da web, e uma falha em qualquer etapa pode ser reprocessada pelo admin sem refazer as etapas anteriores.

## Fora de escopo

- Plataforma de streaming própria, app mobile ou player além da tag `<audio>` da web.
- Episódios personalizados por usuário.
- IA fora das etapas de curadoria e roteiro (ex.: resumo automático na web, chatbot).
- Celery, Redis, filas ou microsserviços (monólito com APScheduler).
- Canais além do Telegram e do feed RSS de podcast (o `Distributor` permite acrescentar depois).
- Edição manual do roteiro antes do áudio.

## Stack e dependências

Aprovada (ADR 0001 e Fase 0): Python 3.12, FastAPI, SQLAlchemy 2 + Alembic, SQLite, Jinja2 + HTMX, APScheduler, `uv`, `ruff`, `pytest`. Versões no `pyproject.toml`.

Já em uso: `pydantic-settings`, `httpx`, `feedparser` (Fases 3 e 4).

Novas, por fase (cada uma com licença conferida e registrada no relatório da fase):

| Fase | Dependência | Tipo | Situação |
|---|---|---|---|
| 5 | `edge-tts` | pacote Python | aprovada (ADR 0002); conferir licença |
| 5 | `ffmpeg` | binário do sistema | aprovado (ADR 0002); fora do `pyproject`, documentado no README |
| 5 | `piper-tts` + voz pt-BR | pacote + modelo | **D10 em aberto** |
| 6 | `apscheduler` (3.x) | pacote Python | aprovado na stack |
| 8 | `jinja2`, `python-multipart`, `itsdangerous` (sessão do Starlette) | pacotes Python | jinja2 aprovado; os outros dois são **P4** |

Nenhum serviço externo novo sem entrada no `FEASIBILITY.md` (regra 6 do `CLAUDE.md`).

## Arquitetura

Monólito modular (estrutura no `.claude/CLAUDE.md`). Fluxo de um episódio:

```
scheduler / CLI / admin web
        │ cria Episode (period_key = semana ISO, UNIQUE)
        ▼
episodes/pipeline.py ── grava status antes e depois de cada etapa (commit por etapa)
   researching  → news/      NewsSource.fetch → NewsItem + EpisodeNewsItem
   scripting    → content/   run_scripting(episode, llm)            (Fase 4, pronto)
   synthesizing → audio/     run_synthesis(episode, tts, storage)   (Fase 5)
   distributing → distribution/ run_distribution(episode, distributors) (Fases 6 e 7)
   published
```

Regras que valem para todas as fases:
- Cada etapa é uma função `run_<etapa>(episode, ...) -> bool` que só altera objetos da sessão, faz a transição pela máquina de estados (`episodes/state.py`: `advance` em sucesso, `fail` em erro) e **não faz commit**. Quem faz commit é o pipeline. Padrão já usado em `content/stage.py`.
- Integrações externas só pelas interfaces (`NewsSource`, `LLMProvider`, `TTSProvider`, `AudioStorage`, `Distributor`). Cada provedor tem uma `factory` que escolhe a implementação por variável de ambiente.
- Domínio não importa `web/`. A web chama funções de `episodes/`.
- O pipeline é síncrono e roda em thread (APScheduler ou `BackgroundTasks`), nunca dentro de uma rota `async` (o edge-tts usa `asyncio.run()` por dentro; ADR 0005).

## Contratos

### Já existentes (não mudar sem passar pelo dono)

- `NewsSource.fetch(start, end) -> list[CollectedNews]` (`news/sources.py`).
- `LLMProvider` e `run_scripting(episode, llm, options=None) -> bool` (`content/`).
- `TTSProvider` com `max_chars: int`, `file_extension: str` e `synthesize(text) -> bytes` (`audio/tts.py`).
- `AudioStorage.save(key, data) -> str`, `load(key) -> bytes`, `exists(key) -> bool` (`audio/storage.py`).
- `Distributor.deliver(EpisodeToSend, Recipient) -> None`, com `channel: UserChannel` (`distribution/base.py`).
- Máquina de estados: `start`, `advance`, `fail(episode, error)`, `retry`, `InvalidTransitionError` (`episodes/state.py`).
- Modelos: `Episode`, `Story`, `EpisodeNewsItem`, `Delivery`, `NewsItem`, `User` (schema nas migrations 0001 a 0002).

### Fase 5: áudio

```python
# audio/tts.py (acréscimo)
class TTSError(Exception): ...          # falha do provedor depois das tentativas

# audio/text.py
def speech_paragraphs(script: Script) -> list[str]
    # texto falado: o `text` de cada seção, na ordem; `heading` não é lido
def split_text(paragraphs: list[str], max_chars: int) -> list[str]
    # partes de até max_chars; quebra entre parágrafos, depois entre frases (. ! ? …);
    # frase maior que max_chars é quebrada no último espaço antes do limite;
    # nenhuma parte vazia; " ".join(partes) == " ".join(paragraphs) com espaços normalizados.
    # Exceção (Fase 5, decisão 32): palavra maior que max_chars é cortada em pedaços; aí o
    # invariante vale ignorando espaços (a junção insere um espaço no corte)

# audio/edge.py
class EdgeTTSProvider(TTSProvider):
    file_extension = "mp3"
    def __init__(self, voice: str, max_chars: int, timeout: float,
                 max_attempts: int, retry_wait: float, communicate_factory=None): ...
    # communicate_factory: ponto de injeção para os testes (sem rede); padrão edge_tts.Communicate
    # novas tentativas com espera dobrando; depois do limite levanta TTSError

# audio/fallback.py
class FallbackTTSProvider(TTSProvider):
    def __init__(self, primary: TTSProvider, fallback: TTSProvider): ...
    # usa o primário; em TTSError, registra WARNING (stage=synthesizing) e tenta o reserva.
    # max_chars = min dos dois. Exige o mesmo file_extension nos dois ou converte na montagem.

# audio/factory.py
def build_tts_provider(settings: Settings) -> TTSProvider   # TTS_PROVIDER=edge; outro valor → ValueError

# audio/assemble.py
class AudioAssemblyError(Exception): ...
def assemble_mp3(parts: list[bytes], input_extension: str, *, bitrate_kbps: int,
                 sample_rate: int, ffmpeg_bin: str = "ffmpeg") -> bytes
    # junta com ffmpeg (concat) num MP3 mono; arquivos temporários num TemporaryDirectory;
    # ffmpeg ausente ou com erro → AudioAssemblyError com o stderr resumido

# audio/storage.py (acréscimo)
class LocalAudioStorage(AudioStorage):
    def __init__(self, base_dir: str | Path): ...   # cria a pasta se não existir
    # key com "/", "\\" ou ".." → ValueError (sem path traversal); save sobrescreve

def audio_key(episode: Episode) -> str
    # "techcast-<period_key>.mp3" (ex.: techcast-2026-W46.mp3) ou "techcast-manual-<id>.mp3"

# audio/stage.py
STAGE = "synthesizing"
def run_synthesis(episode: Episode, tts: TTSProvider, storage: AudioStorage,
                  options: AudioOptions | None = None) -> bool
    # pré: status == synthesizing e episode.script válido (Script.model_validate)
    # sucesso: grava o MP3, preenche episode.audio_path, advance → distributing, True
    # falha (TTSError, AudioAssemblyError, roteiro inválido, MP3 > AUDIO_HARD_LIMIT_MB):
    #   state.fail, audio_path continua None, nada gravado no storage, False
    # MP3 > AUDIO_SOFT_LIMIT_MB: só WARNING (P1)
    # status diferente de synthesizing → InvalidTransitionError
```

Variáveis novas (`config.py` e `.env.example`):

| Variável | Padrão | Uso |
|---|---|---|
| `TTS_PROVIDER` | `edge` | factory |
| `TTS_VOICE` | `pt-BR-ThalitaMultilingualNeural` | edge-tts |
| `TTS_MAX_CHARS` | `3000` | tamanho máximo de cada parte |
| `TTS_TIMEOUT` | `60` | segundos por parte |
| `TTS_MAX_ATTEMPTS` | `3` | tentativas por parte |
| `TTS_RETRY_WAIT` | `5` | espera inicial (dobra) |
| `AUDIO_BITRATE_KBPS` | `64` | 64 a 96 (RNF) |
| `AUDIO_SAMPLE_RATE` | `24000` | 24000 ou 44100 |
| `AUDIO_SOFT_LIMIT_MB` | `10` | acima disso, WARNING |
| `AUDIO_HARD_LIMIT_MB` | `50` | acima disso, falha (limite do Telegram) |
| `FFMPEG_BIN` | `ffmpeg` | caminho do binário |

`AUDIO_DIR` já existe.

### Fase 6: pipeline e agendamento

```python
# episodes/periods.py
def scheduled_period(now: datetime, tz: str) -> tuple[datetime, datetime, str]
    # [início, fim) = 7 dias anteriores a `now` no fuso `tz`, devolvidos em UTC,
    # e period_key = semana ISO de `fim` (ex.: "2026-W46")

# episodes/service.py
def create_scheduled_episode(session, now: datetime) -> Episode | None
    # cria com period_key; IntegrityError do UNIQUE → rollback e None (RF22)
def create_manual_episode(session, now: datetime, days: int = 7) -> Episode   # period_key NULL
def retry_episode(session, episode_id: int) -> Episode   # state.retry; InvalidTransitionError se não falhou

# news/stage.py
STAGE = "researching"
def run_research(episode: Episode, source: NewsSource) -> bool
    # (forma depende de D9) grava NewsItem por URL canônica (reaproveita a linha existente)
    # e cria EpisodeNewsItem (story_id NULL); zero notícias → fail

# distribution/stage.py
STAGE = "distributing"
def run_distribution(episode: Episode, distributors: list[Distributor],
                     storage: AudioStorage) -> bool
    # destinatários: User com is_paused=False e channel_address preenchido, com
    # distributor do canal dele; uma Delivery por (episódio, usuário) (UNIQUE);
    # reaproveita a Delivery existente e só reenvia as que não estão `sent` (RF24);
    # falha individual → Delivery failed com erro, segue para o próximo;
    # o episódio vai para `published` mesmo com entregas falhas (definição do PROJECT.md);
    # zero destinatários → published, com INFO no log

# episodes/pipeline.py
@dataclass(frozen=True)
class PipelineDeps:
    news_source: NewsSource
    llm: LLMProvider
    tts: TTSProvider
    storage: AudioStorage
    distributors: list[Distributor]

def run_episode(session_factory, episode_id: int, deps: PipelineDeps) -> EpisodeStatus
    # pending → start; failed → não roda (use retry_episode antes); published → no-op
    # para cada etapa a partir do status atual: commit antes, roda run_<etapa>, commit depois;
    # para na primeira falha. Episódio já em execução → EpisodeBusyError (P2)
def build_pipeline_deps(settings: Settings) -> PipelineDeps

# Pendências herdadas da Fase 5 (revisão, R4 e R8):
# - rede de segurança no pipeline: exceção inesperada numa etapa → state.fail(episode, erro)
#   e commit, para o episódio nunca ficar preso num status de etapa;
# - episode_id nos logs dos provedores (ex.: ContextVar + filtro de logging), sem mudar
#   a interface TTSProvider

# cli.py  (entrada `techcast` em [project.scripts])
#   uv run techcast episode run [--manual]       cria e roda o episódio
#   uv run techcast episode retry <id>           reprocessa a partir da etapa que falhou
#   uv run techcast news collect                 coleta avulsa (se D9 = coleta diária)

# scheduler/jobs.py
def build_scheduler(settings: Settings) -> BackgroundScheduler
    # job semanal em SCHEDULE_DAY_OF_WEEK / SCHEDULE_HOUR / SCHEDULE_TIMEZONE (D5);
    # job diário de coleta se D9 aprovar; iniciado e parado no lifespan do FastAPI
    # (desligável com SCHEDULER_ENABLED=false para testes e dev)
```

### Fase 7: distribuição

```python
# distribution/telegram.py
class TelegramDistributor(Distributor):
    channel = UserChannel.TELEGRAM
    def __init__(self, bot_token: SecretStr, transport: httpx.BaseTransport | None = None,
                 timeout: float = 60): ...
    # POST https://api.telegram.org/bot<token>/sendAudio (multipart: chat_id, audio, caption,
    # title, performer="TechCast"); legenda ≤ 1024 caracteres: título + fontes "• Veículo: título",
    # cortada com "… e mais N fontes"; token e chat_id nunca no log; erro HTTP → exceção

def build_caption(episode: EpisodeToSend, limit: int = 1024) -> str

# distribution/telegram_link.py
def poll_link_updates(client, session) -> int
    # getUpdates com offset; "/start <token>" → User.channel_address = chat_id,
    # link_token = None; token desconhecido → responde mensagem de ajuda; devolve vínculos feitos

# web/feed.py  (só se D3 incluir Spotify)
GET /feed.xml → application/rss+xml
    # RSS 2.0 + namespace itunes: canal com title, description, language=pt-br, itunes:image,
    # itunes:owner (PODCAST_OWNER_EMAIL), itunes:category=Technology, itunes:explicit=false;
    # um <item> por episódio `published` com guid estável, pubDate, enclosure (URL pública,
    # length em bytes, type audio/mpeg) e itunes:duration
GET /audio/{key} → audio/mpeg (do AudioStorage; key inexistente → 404)
```

Variáveis: `TELEGRAM_BOT_TOKEN` (SecretStr), `TELEGRAM_BOT_USERNAME`, `PUBLIC_BASE_URL`, `PODCAST_TITLE`, `PODCAST_DESCRIPTION`, `PODCAST_IMAGE_URL`, `PODCAST_OWNER_NAME`, `PODCAST_OWNER_EMAIL`.

### Fase 8: interface web

| Método e rota | Acesso | Resposta |
|---|---|---|
| `GET /` | público | página de cadastro |
| `POST /signup` | público | HTMX: fragmento com o link `t.me/<bot>?start=<token>` ou erros de validação (422) |
| `GET /episodios` | público | histórico de episódios `published` com `<audio>`; sem dados pessoais |
| `GET /admin/login` · `POST /admin/login` · `POST /admin/logout` | público | senha de `ADMIN_PASSWORD`, comparada com `secrets.compare_digest`; cookie de sessão assinado com `SESSION_SECRET` |
| `GET /admin` | admin | lista de episódios com status, etapa e erro |
| `GET /admin/episodios/{id}` | admin | roteiro, pautas e fontes (URL, veículo, data) |
| `POST /admin/episodios/{id}/retry` | admin | `retry_episode` + pipeline em `BackgroundTasks` |
| `POST /admin/episodios` | admin (D4) | episódio manual + pipeline em `BackgroundTasks` |

Sem login, qualquer `/admin*` (exceto o login) → `303` para `/admin/login`.

## Dados e migrações

- **Fase 5:** sem migration (`Episode.audio_path` já existe).
- **Fase 6:** sem migration prevista. Se D9 pedir controle de coleta (ex.: `collected_at` já existe em `NewsItem`), conferir antes de criar coluna nova.
- **Fase 7:** sem migration se o canal for só Telegram. Canal novo exige migration da `CHECK` de `user_channel`.
- **Fase 8:** sem migration prevista.
- Regra geral: toda mudança de schema é migration nova do Alembic, nunca edição de migration aplicada; `alembic upgrade head` e `downgrade -1` testados.

## Casos de borda

- **Áudio:** frase maior que `TTS_MAX_CHARS`; roteiro com seção vazia; caracteres especiais e emojis no texto; ffmpeg ausente; uma parte falha no meio (nenhum arquivo parcial gravado); MP3 acima dos limites; reprocessamento sobrescreve o arquivo anterior.
- **Pipeline:** segunda execução agendada na mesma semana (não cria outro); episódio já rodando (não roda duas vezes); falha em qualquer etapa retoma dela; processo morto no meio de uma etapa (o status gravado antes da etapa permite reprocessar); semana sem notícias.
- **Distribuição:** usuário pausado ou sem chat vinculado (não recebe); bot bloqueado pelo usuário (403 → Delivery failed); arquivo acima de 50 MB; legenda longa; reenvio não duplica entregas já `sent`.
- **Web:** e-mail repetido no cadastro; campos vazios ou longos demais; dados pessoais nunca na página pública nem no log; sessão de admin expirada.

## Fases

### Fase 0 — Fundação ✅
- Escopo: projeto `uv`, ruff, pytest, `config.py`, logging estruturado, `GET /health`, SQLAlchemy + Alembic.
- TDD: não
- Critérios de aceite:
  - [x] `uv sync`, `uv run pytest`, `uv run ruff check .` e `uv run alembic upgrade head` passam numa cópia limpa
  - [x] `GET /health` retorna 200
- Depende de: —

### Fase 1 — Testes de viabilidade ✅
- Escopo: spikes descartáveis em `spikes/` para feeds, Gemini e vozes de TTS; ADRs 0002, 0003 e 0004.
- TDD: não
- Critérios de aceite:
  - [x] lista de feeds aprovada e medida (ADR 0003)
  - [x] roteiro real gerado com o Gemini, tokens medidos (ADR 0004, `FEASIBILITY.md`)
  - [x] voz escolhida pelo dono: Thalita, edge-tts (ADR 0002)
- Depende de: Fase 0

### Fase 2 — Modelo de dados ✅
- Escopo: modelos, migrations 0001 e 0002, máquina de estados, interfaces dos provedores e fakes (ADR 0005).
- TDD: sim
- Critérios de aceite:
  - [x] `UNIQUE` de `period_key` e as `CHECK`s provadas em teste
  - [x] transições válidas e inválidas da máquina de estados testadas
- Depende de: Fase 0

### Fase 3 — Pesquisa de notícias ✅
- Escopo: `RssNewsSource`, normalização, deduplicação, `config/feeds.toml`.
- TDD: sim
- Critérios de aceite:
  - [x] coleta com fixtures gravadas; feed fora do ar não derruba a coleta
  - [x] teste `live`: 425 itens de 18 veículos
- Depende de: Fase 2

### Fase 4 — Curadoria e roteiro 🟡
- Escopo: `GeminiLLMProvider`, prompts, schemas, geração com novas tentativas, `run_scripting`.
- TDD: sim
- Critérios de aceite:
  - [x] roteiro real (teste `live`) com as seções esperadas e fontes citadas
  - [x] resposta inválida dispara nova tentativa e, depois do limite, deixa `failed` em `scripting`
  - [ ] aceite do dono: revisar as decisões 20 a 25 e um roteiro real em `data/live/script.txt`
- Depende de: Fase 3

### Fase 5 — Geração de áudio ✅
- Escopo: texto falado a partir do roteiro, divisão em partes (RF16), `EdgeTTSProvider` com novas tentativas, `FallbackTTSProvider` genérico, montagem com ffmpeg, `LocalAudioStorage` (RF17), `run_synthesis` (RF15), factory e variáveis de ambiente. Implementação do Piper fica fora (D10).
- Arquivos/módulos prováveis: `audio/text.py`, `audio/edge.py`, `audio/fallback.py`, `audio/assemble.py`, `audio/storage.py`, `audio/factory.py`, `audio/stage.py`, `config.py`, `.env.example`, `tests/test_audio_*.py`, `README.md` (instalar ffmpeg).
- TDD: sim
- Critérios de aceite:
  - [x] `split_text`: nenhuma parte acima de `max_chars`, nenhuma vazia, ordem e texto preservados, frase só é quebrada se for maior que o limite
  - [x] `speech_paragraphs` lê as seções na ordem e não lê os títulos
  - [x] `EdgeTTSProvider` testado com `communicate_factory` falso: sucesso, nova tentativa após erro e `TTSError` depois do limite (sem rede nos testes)
  - [x] `FallbackTTSProvider` usa o reserva quando o primário levanta `TTSError` e registra WARNING
  - [x] `assemble_mp3` gera MP3 mono com o bitrate e a taxa configurados (conferido com `ffprobe`); ffmpeg ausente → `AudioAssemblyError`. Testes que precisam do ffmpeg são pulados com motivo claro se ele não estiver instalado
  - [x] `LocalAudioStorage`: save/load/exists, sobrescrita, `FileNotFoundError`, recusa de path traversal
  - [x] `run_synthesis` com TTS falso: sucesso grava o arquivo, preenche `audio_path` e avança para `distributing`; falha deixa `failed` em `synthesizing` sem `audio_path` nem arquivo; status errado levanta `InvalidTransitionError`
  - [x] teste `live` (`uv run pytest -m live tests/test_audio_live.py -s`): o roteiro gravado em `tests/fixtures/llm/` vira um MP3 único de 12 a 15 min e com menos de 10 MB
  - [x] licença do `edge-tts` registrada no relatório; `ruff` limpo; suíte completa passando
- Depende de: Fase 4

### Fase 6 — Pipeline e agendamento
- Escopo: `run_research`, `run_distribution` genérico (com distributors falsos), `run_episode` com commit por etapa, criação de episódio agendado e manual, reprocessamento (RF20), proteção contra execução simultânea, CLI, APScheduler no lifespan (RF18, RF21, RF22), coleta diária se D9 aprovar.
- Arquivos/módulos prováveis: `episodes/periods.py`, `episodes/service.py`, `episodes/pipeline.py`, `news/stage.py`, `distribution/stage.py`, `scheduler/jobs.py`, `cli.py`, `web/app.py` (lifespan), `pyproject.toml`, testes de ponta a ponta.
- TDD: sim
- Critérios de aceite:
  - [ ] com provedores falsos, um episódio vai de `pending` a `published`
  - [ ] falha forçada no TTS deixa `failed/synthesizing`; o reprocessamento termina sem chamar de novo a pesquisa e o LLM (conferido nos fakes)
  - [ ] segunda criação agendada na mesma semana devolve `None` e não cria linha
  - [ ] duas execuções simultâneas do mesmo episódio: a segunda é recusada
  - [ ] o status é gravado no banco antes e depois de cada etapa (conferido lendo de outra sessão)
  - [ ] entregas: pausados e sem chat não recebem; falha de um usuário não impede os outros; reenvio só para os não `sent`
  - [ ] `uv run techcast episode run --manual` funciona com `SCHEDULER_ENABLED=false`
  - [ ] o job semanal é registrado com dia, hora e fuso de D5 (teste do scheduler sem esperar o horário)
- Depende de: Fase 5; decisões D5, D9 e P2

### Fase 7 — Distribuição
- Escopo: `TelegramDistributor` e legenda (RF23), vínculo do chat por `/start <token>` (RF03), feed RSS e rota do áudio se D3 incluir o Spotify (RF26).
- Arquivos/módulos prováveis: `distribution/telegram.py`, `distribution/telegram_link.py`, `web/feed.py`, `scheduler/jobs.py`, `config.py`, `FEASIBILITY.md`.
- TDD: sim
- Critérios de aceite:
  - [ ] `sendAudio` montado corretamente (testado com `httpx.MockTransport`); token e chat ID fora do log
  - [ ] legenda nunca passa de 1024 caracteres e cita as fontes
  - [ ] `/start <token>` válido vincula o chat e apaga o token; token inválido não vincula
  - [ ] (se Spotify) `/feed.xml` gera XML válido com enclosures e campos `itunes:*` (teste do XML)
  - [ ] teste `live` manual: o episódio chega no Telegram de pelo menos dois usuários de teste e/ou o feed passa num validador
- Depende de: Fase 6; decisões D3 e P3

### Fase 8 — Interface web
- Escopo: cadastro público (RF01, RF02, RF27), histórico com player (RF28), login do admin, roteiro e fontes (RF29), status, reprocessar e episódio manual (RF30).
- Arquivos/módulos prováveis: `web/routes/*.py`, `web/templates/*.html`, `web/auth.py`, `users/service.py`, `config.py`.
- TDD: sim
- Critérios de aceite:
  - [ ] usuário novo se cadastra e recebe o link do bot; e-mail repetido mostra erro
  - [ ] sem login, `/admin` redireciona para `/admin/login`; senha errada não cria sessão
  - [ ] com login, o admin dispara um episódio manual e vê o status mudar
  - [ ] páginas públicas e logs sem e-mail nem chat ID (teste procura os valores na resposta)
- Depende de: Fase 6 (e Fase 7 para o link do bot); decisões D4 e P4

### Fase 9 — Deploy (extra)
- Escopo: `Dockerfile`, `docker-compose.yml` com volumes, VM (D7), HTTPS, backup diário do SQLite, deploy documentado, alerta de orçamento.
- TDD: não
- Critérios de aceite:
  - [ ] `docker compose up` sobe a aplicação localmente com as mesmas variáveis de ambiente
  - [ ] o servidor reinicia e volta sozinho (`restart: unless-stopped`)
  - [ ] o episódio da semana seguinte é gerado e entregue sem ação manual
- Depende de: Fases 7 e 8; decisão D7. A criação da VM, o DNS e os cadastros são feitos pelo dono; o `/executar` prepara os arquivos e para antes de qualquer ação em serviço externo.

## Decisões em aberto

Fechar com `/planejar 001` antes de executar a fase indicada. Ao fechar, mover para o "Registro de decisões" e, se for de arquitetura, criar o ADR.

| # | Pergunta | Sugestão | Necessária na |
|---|---|---|---|
| D3 | Canal do MVP: Telegram, feed RSS do Spotify ou ambos? | Telegram primeiro (não depende do deploy), feed RSS em seguida. O dono prefere o Spotify, mas quer comparar | Fase 7 |
| D4 | Quem pode pedir episódio manual (RF21)? | Só o admin, para proteger as cotas | Fase 8 |
| D5 | Dia e hora do episódio semanal | Segunda-feira, 6h, `America/Sao_Paulo` | Fase 6 |
| D7 | Cadastrar cartão no Google Cloud e na Oracle? | Sim, com alerta de orçamento em US$ 1; senão, outra hospedagem | Fase 9 |
| D9 | Cobertura da semana: os feeds guardam só 0,2 a 2,4 dias | Coleta diária acumulada em `news_items`; a pesquisa do episódio só vincula o que está no banco. Decidir junto um pré-filtro sem LLM ou curadoria em lotes (~200 a 250 mil tokens por semana sem filtro) | Fase 6 |
| D10 | Piper como reserva do TTS: entra no MVP? Qual voz? | Entrar depois da Fase 6 como fase própria; até lá o `FallbackTTSProvider` fica pronto, sem reserva configurada | — (não bloqueia) |
| P1 | Limites do MP3 | WARNING acima de 10 MB, falha acima de 50 MB (limite do Telegram) | Fase 5 (proposta já usada no contrato) |
| P2 | Proteção contra execução simultânea | Lock por episódio no processo (`threading.Lock`), suficiente no monólito de processo único | Fase 6 |
| P3 | Vínculo do Telegram: polling ou webhook? | Polling (`getUpdates`) num job do APScheduler a cada minuto: não exige URL pública antes do deploy | Fase 7 |
| P4 | Dependências da web: `python-multipart` e `itsdangerous` | Aprovar: o FastAPI exige a primeira para formulários; a segunda é a do `SessionMiddleware` do Starlette | Fase 8 |

P1 a P4 são propostas do agente que escreveu esta spec, ainda sem aval do dono.

## Registro de decisões

| # | Decisão | Motivo | Alternativas descartadas | Módulos afetados | Quem decidiu |
|---|---------|--------|--------------------------|------------------|--------------|
| 1 | SQLite com SQLAlchemy 2 e Alembic (ADR 0001) | Zero custo, arquivo único, troca para Postgres sem reescrever | Postgres gerenciado; SQLModel | `db/`, `migrations/` | humano |
| 2 | TTS: edge-tts com a voz Thalita, Piper de reserva (ADR 0002) | Melhor voz ouvida; grátis sem cartão | Google Chirp 3 HD (exige cartão); Gemini TTS (pago) | `audio/` | humano |
| 3 | 18 feeds, 9 BR e 9 estrangeiros (ADR 0003) | Mistura equilibrada pt/en; técnico mas leve | Lista de 14; blogs de empresas | `config/feeds.toml` | humano |
| 4 | LLM: Gemini Flash com modelo de reserva configurável (ADR 0004) | Free tier suficiente; qualidade boa nos spikes | Lite (dispensado pelo dono); Claude via `claude -p` | `content/` | humano |
| 5 | Interfaces ABC e síncronas; RSS fora do `Distributor` (ADR 0005) | Simples de testar; o feed é "pull" | Protocols; interfaces async | todos | humano |
| 6 | Cliente do Gemini com `httpx` direto (ADR 0006) | Menos dependência; controle das novas tentativas | SDK `google-genai` | `content/gemini.py` | humano |
| 7 | Pauta liga-se às notícias por `EpisodeNewsItem.story_id` (SET NULL) | Sem tabela nova; uma notícia em uma pauta por episódio | Tabela `story_news_items` | `episodes/models.py` | humano |
| 8 | `status` e `failed_stage` como enum em `VARCHAR` + `CHECK`, enums separados | `failed_stage` não aceita estados que não são etapas | Enum nativo; um enum só | `episodes/models.py` | humano |
| 9 | Sem `is_admin` em `users`; admin por senha de ambiente | Um admin só; menos superfície | Usuário admin no banco | `users/`, `web/` | humano |
| 10 | Máquina de estados em `episodes/state.py`, sem commit | Testável sem banco; o pipeline controla a transação | Métodos no modelo; biblioteca externa | `episodes/` | humano |
| 11 | `retry` limpa `failed_stage` e `error_message` | O histórico fica nos logs | Tabela de tentativas | `episodes/state.py` | humano |
| 12 | CHECK `failed_stage` preenchido se e só se `status = failed`, na migration 0002 | Banco recusa estado incoerente | Migration 0003 | `migrations/` | humano |
| 13 | Sem transição `pending → failed`; `published` é terminal | Toda falha ocorre numa etapa; reenvio é por `Delivery` | — | `episodes/state.py` | humano |
| 14 | `UserChannel` só com `telegram` | O feed RSS é público, não um canal por usuário | Canal `rss` por usuário | `users/models.py` | agente |
| 15 | Deduplicação por URL canônica ou título parecido (difflib por palavras, 0,9) | Conservador: duplicata que escapa a curadoria agrupa | difflib por letras (juntava notícias diferentes) | `news/dedup.py` | agente |
| 16 | Erro num feed vira WARNING e a coleta segue; config inválida falha alto | Um feed fora do ar não derruba o episódio | Falhar a coleta inteira | `news/rss.py` | agente |
| 17 | Coleta guarda `updated` quando falta `published` (Atom) | Feeds Atom sem `published` | Descartar o item | `news/rss.py` | agente |
| 18 | Gemini: novas tentativas em 429/5xx/timeout com espera dobrando; falha imediata em 4xx | Taxa alta de 503 nos spikes | Sem nova tentativa | `content/gemini.py` | agente |
| 19 | `LLM_FALLBACK_MODEL` vazio por padrão | `gemini-3.6-flash` é apelido do 3.5, não serve de reserva | Usar o 3.6 | `config.py` | agente |
| 20 | O roteiro cita pautas (`story_numbers`), não notícias | As fontes de cada seção são as notícias das pautas | Citar ids de notícia | `content/schemas.py` | agente (aguarda aceite) |
| 21 | Categorias fixas em `Category` (10 valores) | O `enum` impede o modelo de inventar | Texto livre | `content/schemas.py` | agente (aguarda aceite) |
| 22 | Vida pessoal só quando afeta empresa, produto ou mercado | Regra editorial pedida pelo dono | — | `content/prompts.py` | agente (aguarda aceite) |
| 23 | 6 a 10 pautas, com 1 ou 2 técnicas e 1 ou 2 de cultura tech | Público da área, sem ficar maçante | — | `content/prompts.py` | agente (aguarda aceite) |
| 24 | Alvo de 1.800 a 2.100 palavras no prompt; validação aceita 1.500 a 2.250 | Margem para o modelo errar sem nova chamada | Mesma faixa nos dois | `content/` | agente (aguarda aceite) |
| 25 | `run_scripting` faz a transição de estado; o pipeline só faz commit | Etapa autocontida; padrão das próximas etapas | Transição no pipeline | `content/stage.py` | agente (aguarda aceite) |
| 26 | Desenvolvimento pelo fluxo `/planejar` + `/executar` com esta spec única; TASKS.md arquivado | Automatizar a execução do plano | Manter TASKS.md como backlog | `docs/`, `.claude/CLAUDE.md` | humano |
| 27 | Agentes podem criar branch, commitar e fazer push; merge e PR com o dono | Automação das fases sem parar para o git | Git só com o dono | `.claude/CLAUDE.md` | humano |
| 28 | `AudioOptions` como dataclass em `audio/stage.py` com `from_settings()` | Contrato não definia o tipo; mantém a etapa testável sem `Settings` | Passar `Settings` direto | `audio/stage.py` | agente (escritor-de-testes) |
| 29 | `FallbackTTSProvider` exige o mesmo `file_extension` nos dois provedores (`ValueError` no `__init__`) | Formatos misturados fazem o ffmpeg descartar partes em silêncio (achado da revisão, B2) | Converter na montagem | `audio/fallback.py` | agente (implementador) |
| 30 | `assemble_mp3` reencoda tudo (concat + mono, `-ar`, `-b:a`) e transforma qualquer `OSError` em `AudioAssemblyError` | Formato garantido mesmo com partes heterogêneas; episódio nunca preso em `synthesizing` | `-c copy` | `audio/assemble.py` | agente (implementador) |
| 31 | `LocalAudioStorage`: key validada por regex (`[A-Za-z0-9][A-Za-z0-9._-]*`, sem `..`) e gravação atômica (`.tmp` + rename) | Sem path traversal (a rota `/audio/{key}` da Fase 7 vai usar `load`); sem MP3 pela metade | Só checar `/` e `..` | `audio/storage.py` | agente (implementador) |
| 32 | Palavra maior que `max_chars` é cortada em pedaços; invariante de junção vale ignorando espaços | Nenhuma parte acima do limite é o que importa para o TTS | Levantar erro | `audio/text.py` | agente (implementador) |
| 33 | Laço de eventos já ativo no `EdgeTTSProvider` → `TTSError` imediato, sem novas tentativas | Erro de uso, não falha transitória (ADR 0005: pipeline roda em thread) | Novas tentativas | `audio/edge.py` | agente (implementador) |
| 34 | `Settings` valida soft < hard, bitrate entre 64 e 96, sample rate 24000 ou 44100 | Configuração errada falha na inicialização, não no meio do episódio | Sem validação | `config.py` | agente (implementador) |
| 35 | `episode_id` nos logs dos provedores de TTS e rede de segurança para exceções inesperadas adiados para a Fase 6 | Exigem contexto do pipeline; o erro da etapa já registra o `episode_id` | Mudar a interface `TTSProvider` | `episodes/pipeline.py` (Fase 6) | agente (revisor/implementador) |
