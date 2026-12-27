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
| 4 | Curadoria e roteiro | ✅ concluída | `fase-4-curadoria-e-roteiro` (PR #4) | — |
| 5 | Geração de áudio | ✅ concluída | `fase-5-geracao-de-audio` (PR #6) | — |
| 6 | Pipeline e agendamento | 🟡 implementada, aguardando aceite | `fase-6-pipeline-e-agendamento` | episódio manual real gerado em produção em 2026-12-26; falta registrar os tokens da curadoria (critério 16) |
| 7 | Distribuição | 🟡 implementada, aguardando aceite | `fase-7-distribuicao` (a partir da `fase-6`) | Telegram entregue a 1 usuário e feed aceito pelo Spotify em 2026-12-26; faltam o 2º usuário e o validador de podcast |
| 8 | Interface web | 🟡 implementada, aguardando aceite | `fase-8-interface-web` (a partir da `fase-7`) | — (aceite do dono navegando pela web) |
| 9 | Deploy (extra) | 🟡 no ar numa VM **temporária**, aguardando aceite | `fase-9-deploy` (a partir da `fase-8`) | **até 2027-01-20:** escolher a hospedagem definitiva (D11) e migrar `data/` e `.env`; o crédito que paga a VM acaba em 2027-01-22. Ver "Situação do deploy" abaixo |

Status: ✅ concluída · 🟡 implementada, aguardando aceite · 🔄 em execução · ⬜ pronta · ⛔ bloqueada por decisão em aberto

### Situação do deploy (2026-12-26)

- **No ar:** <https://techcast.duckdns.org>, com HTTPS, `/feed.xml`, capa em `/static/cover.jpg` e bot do Telegram. Podcast público no Spotify, com o episódio manual `techcast-episode-1`.
- **Onde:** VM `VM.Standard.E5.Flex` (AMD, 1 OCPU, 12 GB, Ubuntu 24.04) na Oracle, região de Chicago, paga com o crédito de teste de US$ 300 (estimativa do console: US$ 42,18 por mês). Sem upgrade para Pay As You Go, o cartão não é cobrado, e a Oracle toma a VM de volta no fim do crédito.
- **Por que não a A1 gratuita:** "Out of host capacity" nos três domínios de disponibilidade, inclusive com 1 OCPU e 6 GB. A `VM.Standard.E2.1.Micro` não apareceu na lista de formas.
- **Falta validar:** episódio automático de segunda, 2026-12-28, às 6h; `sudo reboot` com a volta sozinha; cron do backup e restauração de teste; build em `linux/arm64`.
- **Próximo passo:** conferir o episódio de 2026-12-28 e decidir a D11.

Fases 0 a 4 foram feitas antes do fluxo `/planejar` + `/executar`; o histórico delas está em [`docs/relatorios/001/LEGADO.md`](../relatorios/001/LEGADO.md).

## Contexto e objetivo

Gerar, toda semana e sem ação manual, um podcast de 10 a 15 minutos em português brasileiro com as principais notícias de tecnologia: coletar notícias de feeds RSS, usar um LLM para curadoria e roteiro, converter em áudio com TTS e distribuir o episódio aos usuários cadastrados. Custo recorrente zero. Detalhes do problema, público e requisitos em [PROJECT.md](../PROJECT.md).

O MVP está pronto quando: o episódio da semana é gerado no horário agendado, chega aos usuários pelo Telegram e fica no feed RSS do podcast (D3), aparece no histórico da web, e uma falha em qualquer etapa pode ser reprocessada pelo admin sem refazer as etapas anteriores.

## Fora de escopo

- Plataforma de streaming própria, app mobile ou player além da tag `<audio>` da web.
- Episódios personalizados por usuário.
- IA fora das etapas de curadoria e roteiro (ex.: resumo automático na web, chatbot).
- Celery, Redis, filas ou microsserviços (monólito com APScheduler).
- Canais além do Telegram e do feed RSS de podcast (o `Distributor` permite acrescentar depois).
- Piper como TTS de reserva (decisão 40) e limpeza de notícias antigas em `news_items`: demandas futuras.
- Edição manual do roteiro antes do áudio.

## Stack e dependências

Aprovada (ADR 0001 e Fase 0): Python 3.12, FastAPI, SQLAlchemy 2 + Alembic, SQLite, Jinja2 + HTMX, APScheduler, `uv`, `ruff`, `pytest`. Versões no `pyproject.toml`.

Já em uso: `pydantic-settings`, `httpx`, `feedparser` (Fases 3 e 4).

Novas, por fase (cada uma com licença conferida e registrada no relatório da fase):

| Fase | Dependência | Tipo | Situação |
|---|---|---|---|
| 5 | `edge-tts` | pacote Python | aprovada (ADR 0002); conferir licença |
| 5 | `ffmpeg` | binário do sistema | aprovado (ADR 0002); fora do `pyproject`, documentado no README |
| — | `piper-tts` + voz pt-BR | pacote + modelo | fora do MVP (decisão 40); entra como demanda futura |
| 6 | `apscheduler` (3.x) | pacote Python | aprovado na stack; ainda não está no `pyproject.toml` |
| 7 | — | — | feed RSS montado com `xml.etree.ElementTree` (biblioteca padrão); Telegram com `httpx`, já em uso |
| 8 | `jinja2`, `python-multipart`, `itsdangerous` (sessão do Starlette) | pacotes Python | aprovados (jinja2 na stack; os outros dois na decisão 44) |
| 9 | Docker, Caddy (HTTPS) | imagens e binários fora do `pyproject` | aprovados com a hospedagem na Oracle (ADR 0010) |

Nenhum serviço externo novo sem entrada no `FEASIBILITY.md` (regra 6 do `CLAUDE.md`).

## Arquitetura

Monólito modular (estrutura no `.claude/CLAUDE.md`). Fluxo de um episódio:

```
scheduler (diário, 23h) ── news/collect.py: NewsSource.fetch → NewsItem (acumula a semana; ADR 0007)

scheduler (segunda, 6h) / CLI / admin web
        │ cria Episode (period_key = semana ISO, UNIQUE)
        ▼
episodes/pipeline.py ── trava de arquivo por episódio (ADR 0008);
                        grava status antes e depois de cada etapa (commit por etapa)
   researching  → news/      última coleta + NewsItem do período → pré-filtro → EpisodeNewsItem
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
- O servidor roda com **um processo só** (`uvicorn` sem `--workers`): o APScheduler vive no lifespan, e cada processo extra teria o seu agendador. O `UNIQUE` de `period_key` e a trava de arquivo (ADR 0008) impedem o estrago se isso acontecer por engano, mas o job rodaria duas vezes.

## Contratos

### Já existentes (não mudar sem passar pelo dono)

- `NewsSource.fetch(start, end) -> list[CollectedNews]` (`news/sources.py`).
- `LLMProvider` e `run_scripting(episode, llm, options=None) -> bool` (`content/`).
- `TTSProvider` com `max_chars: int`, `file_extension: str` e `synthesize(text) -> bytes` (`audio/tts.py`).
- `AudioStorage.save(key, data) -> str`, `load(key) -> bytes`, `exists(key) -> bool` (`audio/storage.py`). A Fase 7 acrescenta `size(key) -> int` (decisão 42).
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

Decisões que moldam este contrato: D5 (segunda, 6h, `America/Sao_Paulo`), D9 (coleta diária às 23h e pré-filtro sem LLM; ADR 0007), P2 (trava de arquivo; ADR 0008).

```python
# episodes/periods.py
def scheduled_period(now: datetime, tz: str) -> tuple[datetime, datetime, str]
    # [início, fim) = 7 dias anteriores a `now` no fuso `tz`, devolvidos em UTC,
    # e period_key = semana ISO de `fim` no fuso `tz` (ex.: "2026-W46").
    # Segunda 2026-11-16 06:00 em São Paulo → [2026-11-09 09:00Z, 2026-11-16 09:00Z), "2026-W47"
    # `now` sem fuso (naive) → ValueError

# episodes/service.py
def create_scheduled_episode(session, now: datetime, tz: str) -> Episode | None
    # cria com period_key; IntegrityError do UNIQUE → rollback e None (RF22); faz commit
def create_manual_episode(session, now: datetime, days: int = 7) -> Episode
    # period_key NULL; período = `days` dias anteriores a `now`; faz commit
def retry_episode(session, episode_id: int) -> Episode
    # state.retry e commit; InvalidTransitionError se não está `failed`;
    # EpisodeNotFoundError se o id não existe

# news/collect.py  (coleta diária, ADR 0007)
@dataclass(frozen=True)
class CollectResult:
    fetched: int   # itens devolvidos pela fonte
    new: int       # linhas novas em news_items
def collect_news(session, source: NewsSource, start: datetime, end: datetime) -> CollectResult
    # grava cada CollectedNews como NewsItem; URL canônica já existente → não duplica nem
    # sobrescreve (a primeira coleta vence); faz flush, não faz commit
def run_collection_job(session_factory, source: NewsSource, now: datetime, days: int = 7) -> CollectResult
    # job diário: coleta [now - days, now), commit; exceção da fonte → ERROR no log, sem propagar
    # (o agendador não pode morrer por causa de uma coleta)

# news/prefilter.py  (pré-filtro sem LLM, ADR 0007)
def select_candidates(items: list[NewsItem], max_items: int) -> list[NewsItem]
    # devolve no máximo max_items, de forma determinística (mesma entrada → mesma saída);
    # len(items) <= max_items → devolve todos.
    # 1. cobertura de cada notícia = nº de OUTROS veículos com título parecido
    #    (Jaccard das palavras normalizadas com 4+ letras >= NEWS_COVERAGE_THRESHOLD, padrão 0,5);
    # 2. cota por veículo = max_items // nº de veículos; sobra de veículos com menos itens que a
    #    cota é redistribuída aos demais, até completar max_items;
    # 3. dentro de cada veículo: cobertura (desc), depois publicação (desc), depois id (asc).
    # Deve rodar em menos de 5 s com 3.000 itens (sem LLM, sem rede).

# news/stage.py
STAGE = "researching"
@dataclass(frozen=True)
class ResearchOptions:
    max_items: int = 450              # NEWS_MAX_ITEMS
    coverage_threshold: float = 0.5   # NEWS_COVERAGE_THRESHOLD
    @classmethod
    def from_settings(cls, settings: Settings) -> "ResearchOptions": ...
def run_research(episode: Episode, source: NewsSource, options: ResearchOptions | None = None) -> bool
    # pré: status == researching (senão InvalidTransitionError, sem chamar a fonte)
    # 1. última coleta: collect_news(período do episódio); exceção da fonte → WARNING e segue
    #    com o que já está no banco (a coleta diária já acumulou a semana)
    # 2. NewsItem com published_at em [period_start, period_end) → select_candidates
    # 3. remove os EpisodeNewsItem anteriores do episódio (reprocessamento) e cria um por
    #    candidato, com story_id NULL
    # zero candidatos → state.fail("nenhuma notícia no período"), nenhum vínculo criado, False
    # sucesso → advance → scripting, True. Log INFO com fetched, new, in_period, selected.

# distribution/stage.py
STAGE = "distributing"
def run_distribution(episode: Episode, distributors: list[Distributor],
                     storage: AudioStorage) -> bool
    # pré: status == distributing e audio_path preenchido
    # monta um EpisodeToSend: title = Script.title, audio = storage.load(audio_path),
    #   audio_filename = audio_path, sources = notícias ligadas a pautas (story_id não NULL)
    # destinatários: User com is_paused=False e channel_address preenchido, com
    #   distributor do canal dele (usuário de canal sem distributor → ignorado com WARNING);
    # uma Delivery por (episódio, usuário) (UNIQUE); reaproveita a Delivery existente e só
    #   reenvia as que não estão `sent` (RF24); attempted_at gravado em cada tentativa;
    # falha individual (qualquer Exception do deliver) → Delivery failed com o erro
    #   (sem chat ID nem token), segue para o próximo;
    # o episódio vai para `published` mesmo com entregas falhas (definição do PROJECT.md);
    # zero destinatários → published, com INFO no log;
    # falha ao carregar o áudio (FileNotFoundError/OSError) → state.fail, False

# episodes/locks.py  (P2, ADR 0008)
class EpisodeBusyError(Exception): ...
@contextmanager
def episode_lock(locks_dir: Path, episode_id: int) -> Iterator[None]
    # fcntl.flock(LOCK_EX | LOCK_NB) em <locks_dir>/episode-<id>.lock; cria a pasta se faltar;
    # já travado (por outra thread ou outro processo) → EpisodeBusyError na hora, sem esperar;
    # o arquivo fica no disco (apagá-lo abriria uma corrida); o SO solta a trava se o processo morrer

# logging.py (acréscimo; pendência R4 da Fase 5)
@contextmanager
def log_context(**fields) -> Iterator[None]
    # guarda os campos num ContextVar enquanto o bloco roda (aninhável: o interno soma aos
    # de fora e restaura ao sair); um logging.Filter instalado em configure_logging copia
    # esses campos para todo registro que ainda não os tem. Assim os logs do edge-tts e do
    # FallbackTTSProvider saem com episode_id e stage sem mudar a interface TTSProvider.

# episodes/pipeline.py
@dataclass(frozen=True)
class PipelineDeps:
    news_source: NewsSource
    llm: LLMProvider
    tts: TTSProvider
    storage: AudioStorage
    distributors: list[Distributor]
    research_options: ResearchOptions | None = None
    generation_options: GenerationOptions | None = None   # o que run_scripting já aceita
    audio_options: AudioOptions | None = None

def run_episode(session_factory, episode_id: int, deps: PipelineDeps, locks_dir: Path) -> EpisodeStatus
    # dentro de episode_lock (já travado → EpisodeBusyError, nada muda no banco)
    # pending → start e commit; failed → não roda, devolve FAILED (use retry_episode antes);
    # published → no-op, devolve PUBLISHED; status de etapa (processo morto no meio) → roda a
    #   partir dessa etapa;
    # para cada etapa a partir do status atual, dentro de log_context(episode_id, stage):
    #   commit antes, roda run_<etapa>, commit depois; para na primeira que devolver False.
    # Rede de segurança (pendência R3/R8 da Fase 5): exceção inesperada numa etapa →
    #   session.rollback(), recarrega o episódio, state.fail(episode, "erro inesperado:
    #   <Tipo>: <mensagem>"[:500]), commit, log com traceback (logger.exception); devolve FAILED.
    #   Nunca deixa o episódio preso num status de etapa. InvalidTransitionError também cai aqui.
    # devolve o status final.

def build_pipeline_deps(settings: Settings) -> PipelineDeps
    # usa as factories de cada provedor; distributors vem de build_distributors(settings)
    # (Fase 6: lista vazia; Fase 7 acrescenta o Telegram)

# cli.py  (entrada `techcast = "techcast.cli:main"` em [project.scripts]; argparse da biblioteca padrão)
#   uv run techcast episode run              cria o episódio agendado da semana atual e roda
#                                            (já existe → avisa e roda o existente, se não estiver published)
#   uv run techcast episode run --manual [--days N]   cria um episódio manual e roda
#   uv run techcast episode retry <id>       retry_episode + run_episode
#   uv run techcast news collect             coleta avulsa (o mesmo do job diário)
# Saída: uma linha com o id e o status final. Código de saída: 0 se published, 1 se failed,
# 2 se o episódio estava ocupado (EpisodeBusyError) ou não existe.

# scheduler/jobs.py
def build_scheduler(settings: Settings, session_factory, deps_factory) -> BackgroundScheduler
    # BackgroundScheduler (APScheduler 3.x) com fuso SCHEDULE_TIMEZONE e dois jobs:
    #  - "weekly_episode": CronTrigger(day_of_week=SCHEDULE_DAY_OF_WEEK, hour=SCHEDULE_HOUR,
    #    minute=SCHEDULE_MINUTE) → create_scheduled_episode + run_episode;
    #    misfire_grace_time=3600 e coalesce=True (servidor desligado no horário: roda ao voltar,
    #    se for dentro de 1 h, e uma vez só)
    #  - "daily_collect": CronTrigger(hour=NEWS_COLLECT_HOUR, minute=0) → run_collection_job,
    #    só se NEWS_COLLECT_ENABLED
    # max_instances=1 nos dois. Exceções dos jobs viram log ERROR, sem derrubar o agendador.
    # web/app.py: o lifespan cria e inicia o agendador se SCHEDULER_ENABLED, e o desliga
    # (shutdown(wait=False)) ao encerrar.
```

Variáveis novas (`config.py` e `.env.example`):

| Variável | Padrão | Uso |
|---|---|---|
| `SCHEDULER_ENABLED` | `true` | liga o APScheduler no lifespan; `false` em testes e na CLI |
| `SCHEDULE_DAY_OF_WEEK` | `mon` | job semanal (D5) |
| `SCHEDULE_HOUR` | `6` | job semanal (D5) |
| `SCHEDULE_MINUTE` | `0` | job semanal |
| `SCHEDULE_TIMEZONE` | `America/Sao_Paulo` | fuso dos jobs e do período |
| `NEWS_COLLECT_ENABLED` | `true` | job diário de coleta (D9) |
| `NEWS_COLLECT_HOUR` | `23` | hora da coleta diária, no `SCHEDULE_TIMEZONE` |
| `NEWS_MAX_ITEMS` | `450` | limite do pré-filtro (~40 mil tokens na curadoria, como medido) |
| `NEWS_COVERAGE_THRESHOLD` | `0.5` | similaridade de título para contar cobertura |
| `LOCKS_DIR` | `./data/locks` | pasta das travas de episódio |

### Fase 7: distribuição

Decisões: D3 (Telegram e feed RSS; o cadastro no Spotify só depois do deploy), P3 (vínculo por polling). ADR 0009.

```python
# distribution/telegram.py
class TelegramDistributor(Distributor):
    channel = UserChannel.TELEGRAM
    def __init__(self, bot_token: SecretStr, transport: httpx.BaseTransport | None = None,
                 timeout: float = 60): ...
    # POST https://api.telegram.org/bot<token>/sendAudio (multipart: chat_id, audio, caption,
    # title, performer="TechCast"); resposta "ok": false ou HTTP de erro → TelegramError com a
    # `description` da API (403 = bot bloqueado pelo usuário); token e chat_id nunca no log nem
    # na mensagem da exceção

def build_caption(episode: EpisodeToSend, limit: int = 1024) -> str
    # título + "Fontes:" + uma linha "• Veículo: título" por fonte; se passar do limite,
    # corta nas linhas inteiras e termina com "… e mais N fontes"; nunca passa de `limit`

# distribution/factory.py
def build_distributors(settings: Settings) -> list[Distributor]
    # TELEGRAM_BOT_TOKEN preenchido → [TelegramDistributor]; vazio → [] com WARNING

# distribution/telegram_link.py
class TelegramLinkPoller:
    def __init__(self, bot_token: SecretStr, session_factory,
                 transport: httpx.BaseTransport | None = None): ...
    def poll(self) -> int
        # getUpdates(offset=último update_id + 1, timeout=0); offset guardado em memória
        # (na reinicialização o Telegram reentrega os updates não confirmados; o vínculo é
        # idempotente). "/start <token>" com token de um User → channel_address = chat_id,
        # link_token = None, responde "Pronto! ..." (sendMessage); token desconhecido ou
        # "/start" sem token → responde a mensagem de ajuda, sem vincular.
        # Devolve o número de vínculos feitos. Erro de rede → WARNING, devolve 0.
# scheduler/jobs.py ganha o job "telegram_link" (IntervalTrigger de TELEGRAM_POLL_SECONDS, padrão 60),
# só se TELEGRAM_BOT_TOKEN estiver preenchido.

# audio/storage.py (acréscimo ao contrato existente, aprovado na decisão 42)
class AudioStorage(ABC):
    def size(self, key: str) -> int   # bytes; FileNotFoundError se não existe
class LocalAudioStorage(AudioStorage):
    def path(self, key: str) -> Path  # caminho validado (mesma regra de key); só no storage local

# web/feed.py  (APIRouter incluído em web/app.py)
GET /feed.xml → application/rss+xml; charset=utf-8
    # RSS 2.0 + namespace itunes, montado com xml.etree.ElementTree. Canal: title, link
    # (PUBLIC_BASE_URL), description, language=pt-br, itunes:author, itunes:image
    # (PODCAST_IMAGE_URL), itunes:owner (PODCAST_OWNER_NAME, PODCAST_OWNER_EMAIL),
    # itunes:category text="Technology", itunes:explicit=false, itunes:type=episodic.
    # Um <item> por episódio `published` (mais recente primeiro): title (Script.title),
    # description (as fontes em texto), guid isPermaLink="false" = "techcast-episode-<id>",
    # pubDate em RFC 2822 (updated_at da publicação), enclosure (url = PUBLIC_BASE_URL +
    # "/audio/" + key, length = storage.size, type audio/mpeg) e itunes:duration em segundos,
    # estimado por size * 8 / (AUDIO_BITRATE_KBPS * 1000) (MP3 com bitrate constante).
    # PUBLIC_BASE_URL vazio → 503 com mensagem clara.
GET /audio/{key} → audio/mpeg via FileResponse(storage.path(key)) (aceita Range, que os
    apps de podcast usam); key inválida ou inexistente → 404 (nunca 500)
```

Variáveis: `TELEGRAM_BOT_TOKEN` (SecretStr, vazio = Telegram desligado), `TELEGRAM_BOT_USERNAME`, `TELEGRAM_POLL_SECONDS` (`60`), `PUBLIC_BASE_URL`, `PODCAST_TITLE` (`TechCast`), `PODCAST_DESCRIPTION`, `PODCAST_IMAGE_URL`, `PODCAST_OWNER_NAME`, `PODCAST_OWNER_EMAIL` (público no feed: usar um e-mail dedicado ao podcast; ver `FEASIBILITY.md`).

### Fase 8: interface web

Decisões: D4 (só o admin pede episódio manual), P4 (`python-multipart` e `itsdangerous` aprovados).

| Método e rota | Acesso | Resposta |
|---|---|---|
| `GET /` | público | página de cadastro |
| `POST /signup` | público | HTMX: fragmento com o link `t.me/<TELEGRAM_BOT_USERNAME>?start=<token>` ou erros de validação (422); `link_token` com `secrets.token_urlsafe(24)` |
| `GET /episodios` | público | histórico de episódios `published` com `<audio>` (`/audio/{key}`) e fontes; sem dados pessoais |
| `GET /admin/login` · `POST /admin/login` · `POST /admin/logout` | público | senha de `ADMIN_PASSWORD`, comparada com `secrets.compare_digest`; cookie de sessão assinado com `SESSION_SECRET` (`SessionMiddleware`, `https_only` configurável, expira em `SESSION_MAX_AGE`, padrão 8 h) |
| `GET /admin` | admin | lista de episódios com status, etapa e erro; atualização por HTMX (`hx-trigger="every 5s"`) enquanto houver episódio em execução |
| `GET /admin/episodios/{id}` | admin | roteiro, pautas e fontes (URL, veículo, data) e entregas (usuário pelo id e nome, status, erro) |
| `POST /admin/episodios/{id}/retry` | admin | `retry_episode` + `run_episode` em `BackgroundTasks`; `303` para o detalhe |
| `POST /admin/episodios` | admin (D4) | `create_manual_episode` + `run_episode` em `BackgroundTasks`; `303` para o detalhe |

- Sem login, qualquer `/admin*` (exceto o login) → `303` para `/admin/login`. Implementado como dependência (`Depends(require_admin)`) nas rotas do admin.
- `ADMIN_PASSWORD` ou `SESSION_SECRET` vazios → as rotas do admin respondem `503` (o admin fica desligado, nunca aberto).
- Rotas que disparam o pipeline são `def` (síncronas) ou usam `BackgroundTasks`, nunca chamam o pipeline dentro de `async def` (ADR 0005). `EpisodeBusyError` → mensagem "episódio já em execução".
- Cadastro: nome (1 a 120), e-mail válido (até 254, único, guardado em minúsculas), canal `telegram`. E-mail repetido → 422 com "e-mail já cadastrado" (sem dizer de quem).
- Variáveis: `ADMIN_PASSWORD` (SecretStr), `SESSION_SECRET` (SecretStr), `SESSION_MAX_AGE` (`28800`), `SESSION_HTTPS_ONLY` (`false` em dev, `true` no deploy).

### Fase 9: deploy

Decisão D7: VM ARM da Oracle Cloud Always Free, com cartão só na Oracle e alerta de orçamento de US$ 1; sem cartão no Google Cloud (ADR 0010). Temporariamente, até 2027-01-20, a produção roda numa VM AMD paga com o crédito de teste (decisão 72).

- `Dockerfile` multi-stage com `uv`, imagem `linux/arm64` e `linux/amd64`, ffmpeg instalado, usuário sem root.
- `docker-compose.yml`: serviço `app` (um processo `uvicorn`, `restart: unless-stopped`, volume `./data` com banco, áudios e travas) e serviço `caddy` (HTTPS automático com Let's Encrypt, proxy para o `app`).
- Domínio: subdomínio gratuito (DuckDNS) apontando para o IP da VM. Escolha final do DNS na fase, registrada no `FEASIBILITY.md`.
- `alembic upgrade head` no início do container, antes do `uvicorn`.
- Backup diário do SQLite com `sqlite3 .backup` (cópia consistente com o banco em uso), 7 cópias mantidas, em `data/backups/`.
- `docs/DEPLOY.md`: passo a passo da VM, do DNS, do alerta de orçamento, do primeiro deploy e da atualização.

## Dados e migrações

- **Fase 5:** sem migration (`Episode.audio_path` já existe).
- **Fase 6:** sem migration. A coleta diária usa o que já existe: `news_items.url` `UNIQUE` (não duplica entre coletas) e `collected_at`. O pré-filtro decide quais notícias viram `EpisodeNewsItem`; as demais ficam só em `news_items`. A trava de execução é um arquivo em `LOCKS_DIR`, fora do banco (ADR 0008).
- **Fase 7:** sem migration (canal só `telegram`, decisão 14; o feed RSS não é canal por usuário). O `guid` do feed sai do `id` do episódio e o `pubDate` do `updated_at` do episódio `published` (estado terminal, decisão 13, então não muda mais).
- **Fase 8:** sem migration. E-mail guardado em minúsculas pelo serviço de cadastro.
- **Fase 9:** sem migration; `alembic upgrade head` roda na subida do container. Crescimento de `news_items` com a coleta diária: ~2.800 linhas por semana, ~150 mil por ano (dezenas de MB no SQLite). Limpeza de notícias antigas fica fora do MVP.
- Regra geral: toda mudança de schema é migration nova do Alembic, nunca edição de migration aplicada; `alembic upgrade head` e `downgrade -1` testados.

## Casos de borda

- **Áudio:** frase maior que `TTS_MAX_CHARS`; roteiro com seção vazia; caracteres especiais e emojis no texto; ffmpeg ausente; uma parte falha no meio (nenhum arquivo parcial gravado); MP3 acima dos limites; reprocessamento sobrescreve o arquivo anterior.
- **Coleta e pesquisa:** feed fora do ar no job diário (WARNING, segue); fonte que levanta exceção na última coleta da pesquisa (segue com o banco); a mesma notícia em duas coletas (uma linha só); semana sem notícias (falha em `researching`); menos notícias que `NEWS_MAX_ITEMS` (todas entram); um veículo com 400 itens e outro com 5 (o pequeno entra inteiro, a sobra vai aos grandes); reprocessar a pesquisa não duplica vínculos.
- **Pipeline:** segunda execução agendada na mesma semana (não cria outro); episódio já rodando, na mesma ou em outra thread ou processo (`EpisodeBusyError`); falha em qualquer etapa retoma dela; processo morto no meio de uma etapa (o status de etapa gravado permite rodar de novo a partir dela); exceção inesperada numa etapa (rede de segurança: `failed` com a etapa); servidor desligado no horário do job (roda ao voltar, se for dentro de 1 h); horário de verão no fuso (o Brasil não tem hoje, mas o `CronTrigger` usa o fuso, não UTC).
- **Distribuição:** usuário pausado ou sem chat vinculado (não recebe); bot bloqueado pelo usuário (403 → Delivery failed); arquivo acima de 50 MB (já barrado na Fase 5); legenda longa; reenvio não duplica entregas já `sent`; Telegram sem token configurado (zero distributors → `published` sem entregas, com WARNING); `/start` com token inválido ou já usado; `PUBLIC_BASE_URL` vazio no feed; key inválida em `/audio/{key}`.
- **Web:** e-mail repetido no cadastro (inclusive com maiúsculas diferentes); campos vazios ou longos demais; dados pessoais nunca na página pública nem no log; sessão de admin expirada; `ADMIN_PASSWORD` vazio (admin desligado, não aberto); clique duplo em "reprocessar" (o segundo recebe "já em execução").
- **Deploy:** reinício da VM (container volta sozinho); backup com o banco em uso; certificado HTTPS renovado sem ação manual.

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

### Fase 4 — Curadoria e roteiro ✅
- Escopo: `GeminiLLMProvider`, prompts, schemas, geração com novas tentativas, `run_scripting`.
- TDD: sim
- Critérios de aceite:
  - [x] roteiro real (teste `live`) com as seções esperadas e fontes citadas
  - [x] resposta inválida dispara nova tentativa e, depois do limite, deixa `failed` em `scripting`
  - [x] aceite do dono: revisar as decisões 20 a 25 e um roteiro real em `data/live/script.txt`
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
- Escopo: coleta diária acumulada e pré-filtro sem LLM (D9, ADR 0007), `run_research`, `run_distribution` genérico (com distributors falsos), trava de execução por arquivo (P2, ADR 0008), `run_episode` com commit por etapa e rede de segurança, `episode_id` nos logs dos provedores via `log_context`, criação de episódio agendado e manual, reprocessamento (RF20), CLI, APScheduler no lifespan com o job semanal de segunda às 6h (D5) e o job diário de coleta às 23h (RF18, RF21, RF22).
- Pendências herdadas da Fase 5 (revisão, R3, R4 e R8; decisão 35): a rede de segurança do `run_episode` e o `log_context`. Os dois entram nos critérios de aceite abaixo.
- Arquivos/módulos prováveis: `episodes/periods.py`, `episodes/service.py`, `episodes/locks.py`, `episodes/pipeline.py`, `news/collect.py`, `news/prefilter.py`, `news/stage.py`, `distribution/stage.py`, `distribution/factory.py` (vazio até a Fase 7), `logging.py`, `scheduler/jobs.py`, `cli.py`, `web/app.py` (lifespan), `config.py`, `.env.example`, `pyproject.toml` (`apscheduler`, `[project.scripts]`), `README.md`, testes de ponta a ponta.
- TDD: sim
- Critérios de aceite:
  - [x] `scheduled_period` com a segunda às 6h em São Paulo devolve os 7 dias anteriores em UTC e a semana ISO certa, inclusive na virada do ano (ex.: semana `2027-W01` e `2026-W53`)
  - [x] `collect_news` não duplica uma URL já gravada; o job diário não propaga exceção da fonte
  - [x] `select_candidates`: no máximo `max_items`; determinístico; um veículo pequeno entra inteiro e a sobra vai aos outros; notícia coberta por mais veículos vem antes; 3.000 itens em menos de 5 s
  - [x] `run_research`: liga só notícias do período, até `NEWS_MAX_ITEMS`; exceção da fonte vira WARNING e a etapa segue com o banco; zero notícias → `failed/researching` sem vínculos; reprocessar não duplica vínculos
  - [x] com provedores falsos, um episódio vai de `pending` a `published`
  - [x] falha forçada no TTS deixa `failed/synthesizing`; o reprocessamento termina sem chamar de novo a pesquisa e o LLM (conferido nos fakes)
  - [x] exceção inesperada (ex.: `RuntimeError` num fake) em qualquer etapa deixa `failed` com a etapa e "erro inesperado" na mensagem, nunca um status de etapa
  - [x] episódio parado num status de etapa (processo morto) roda de novo a partir dela
  - [x] segunda criação agendada na mesma semana devolve `None` e não cria linha
  - [x] duas execuções simultâneas do mesmo episódio (duas threads; e um teste com um subprocesso segurando a trava): a segunda levanta `EpisodeBusyError` sem mexer no banco
  - [x] o status é gravado no banco antes e depois de cada etapa (conferido lendo de outra sessão)
  - [x] logs emitidos de dentro de um provedor falso, durante o pipeline, saem com `episode_id` e `stage` (teste com `caplog`), sem mudar a interface `TTSProvider`
  - [x] entregas: pausados e sem chat não recebem; falha de um usuário não impede os outros; reenvio só para os não `sent`; zero destinatários → `published`
  - [x] `uv run techcast episode run --manual` funciona com `SCHEDULER_ENABLED=false` (teste da CLI com fakes; códigos de saída 0, 1 e 2)
  - [x] o job semanal fica registrado na segunda às 6h em `America/Sao_Paulo` e o diário às 23h (teste confere os triggers e o próximo disparo, sem esperar o horário); `SCHEDULER_ENABLED=false` não inicia o agendador
  - [ ] teste `live` manual (`uv run techcast episode run --manual` com os provedores reais e Telegram desligado): episódio `published` sem entregas, com MP3; tokens de entrada da curadoria registrados no relatório (esperado: perto de 40 mil)
- Depende de: Fase 5

### Fase 7 — Distribuição
- Escopo: `TelegramDistributor` e legenda (RF23), `build_distributors`, vínculo do chat por `/start <token>` com polling (RF03, P3), job do poller no agendador, `AudioStorage.size` e `LocalAudioStorage.path`, feed RSS de podcast e rota do áudio (RF26, D3). O cadastro do feed no Spotify fica para a Fase 9 (precisa de HTTPS público).
- Arquivos/módulos prováveis: `distribution/telegram.py`, `distribution/telegram_link.py`, `distribution/factory.py`, `audio/storage.py`, `web/feed.py`, `web/app.py`, `scheduler/jobs.py`, `config.py`, `.env.example`, `README.md` (criar o bot no BotFather), `FEASIBILITY.md`.
- TDD: sim
- Critérios de aceite:
  - [x] `sendAudio` montado corretamente (testado com `httpx.MockTransport`); 403 vira `TelegramError` com a descrição; token e chat ID fora do log e da mensagem de erro (teste procura os valores em `caplog` e na exceção)
  - [x] legenda nunca passa de 1024 caracteres, cita as fontes e termina com "… e mais N fontes" quando corta
  - [x] `/start <token>` válido vincula o chat e apaga o token; token inválido ou já usado não vincula e responde a ajuda; o offset avança (o mesmo update não é processado duas vezes na mesma execução)
  - [x] sem `TELEGRAM_BOT_TOKEN`, `build_distributors` devolve `[]` e o job do poller não é registrado
  - [x] `/feed.xml` gera XML válido (lido de volta com `ElementTree`) com os campos obrigatórios do canal e do item, `enclosure` com `length` em bytes, `guid` estável e `pubDate` em RFC 2822; só episódios `published`
  - [x] `/audio/{key}` devolve o MP3 com suporte a `Range` (206); key inválida (`..`, `/`) ou inexistente → 404
  - [ ] teste `live` manual: o episódio chega no Telegram de pelo menos dois usuários de teste; o `feed.xml` local passa num validador de podcast (colando o XML)
- Depende de: Fase 6

### Fase 8 — Interface web
- Escopo: cadastro público (RF01, RF02, RF27), histórico com player (RF28), login do admin, roteiro, fontes e entregas (RF29), status, reprocessar e episódio manual só pelo admin (RF30, D4).
- Arquivos/módulos prováveis: `web/routes/*.py`, `web/templates/*.html`, `web/auth.py`, `users/service.py`, `config.py`, `.env.example`, `pyproject.toml` (`jinja2`, `python-multipart`, `itsdangerous`).
- TDD: sim
- Critérios de aceite:
  - [x] usuário novo se cadastra e recebe o link do bot; e-mail repetido (mesmo com maiúsculas diferentes) mostra erro; campos inválidos → 422 com a mensagem
  - [x] sem login, `/admin` redireciona para `/admin/login`; senha errada não cria sessão; `ADMIN_PASSWORD` vazio → 503
  - [x] com login, o admin dispara um episódio manual e o reprocessamento (pipeline com fakes em `BackgroundTasks`) e vê o status mudar; clique duplo → "já em execução"
  - [x] `/episodios` lista só `published`, com `<audio>` e fontes
  - [x] páginas públicas e logs sem e-mail nem chat ID (teste procura os valores na resposta e no `caplog`)
- Depende de: Fases 6 e 7 (link do bot e rota do áudio)

### Fase 9 — Deploy (extra)
- Escopo: `Dockerfile`, `docker-compose.yml` com volumes e Caddy (HTTPS), VM ARM na Oracle Always Free (D7, ADR 0010), DNS, backup diário do SQLite, `docs/DEPLOY.md`, alerta de orçamento, cadastro do feed no Spotify.
- TDD: não
- Critérios de aceite:
  - [ ] `docker compose up` sobe a aplicação localmente com as mesmas variáveis de ambiente, e a imagem builda para `linux/arm64` (parcial: validado em `linux/amd64` na VM em 2026-12-26; falta o arm64)
  - [ ] o servidor reinicia e volta sozinho (`restart: unless-stopped`); dados persistem no volume
  - [ ] backup diário gerado e restaurado com sucesso num teste manual
  - [x] `https://<domínio>/feed.xml` acessível e cadastrado no Spotify for Creators (ação do dono; 2026-12-26)
  - [ ] o episódio da semana seguinte é gerado e entregue sem ação manual
- Depende de: Fases 7 e 8. A criação da conta e da VM na Oracle (com o cartão), o alerta de orçamento, o DNS e o cadastro no Spotify são feitos pelo dono; o `/executar` prepara os arquivos e o passo a passo e para antes de qualquer ação em serviço externo. Se a Oracle não tiver capacidade ARM disponível, a fase para e volta ao `/planejar`.

## Decisões em aberto

A D11 está aberta (hospedagem definitiva). As decisões D3, D4, D5, D7, D9, D10 e P1 a P4 foram fechadas no `/planejar` de 2026-12-10 (decisões 36 a 46 no registro abaixo). Pergunta nova que bloquear uma fase entra aqui, com a sugestão e a fase em que é necessária.

| # | Pergunta | Sugestão | Necessária na |
|---|---|---|---|
| D11 | Onde o TechCast roda depois do crédito de teste? (a) VM A1 da Oracle Always Free, se surgir vaga: funciona 24 h e mantém o domínio, mas pode ser recuperada por ociosidade; (b) PC do dono com Tailscale Funnel: não depende da Oracle, mas sai do ar com o PC desligado, muda o endereço do feed (atualizar no Spotify) e o agendador só recupera atraso de até 1 h (decisão 49) | Continuar tentando a A1 (até 2 OCPUs e 12 GB no total); se não houver vaga até 2027-01-20, usar o PC. A opção (b) exige ADR novo e registro no `FEASIBILITY.md` | Fase 9, até 2027-01-20 |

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
| 20 | O roteiro cita pautas (`story_numbers`), não notícias | As fontes de cada seção são as notícias das pautas | Citar ids de notícia | `content/schemas.py` | agente (aceito pelo dono) |
| 21 | Categorias fixas em `Category` (10 valores) | O `enum` impede o modelo de inventar | Texto livre | `content/schemas.py` | agente (aceito pelo dono) |
| 22 | Vida pessoal só quando afeta empresa, produto ou mercado | Regra editorial pedida pelo dono | — | `content/prompts.py` | agente (aceito pelo dono) |
| 23 | 6 a 10 pautas, com 1 ou 2 técnicas e 1 ou 2 de cultura tech | Público da área, sem ficar maçante | — | `content/prompts.py` | agente (aceito pelo dono) |
| 24 | Alvo de 1.800 a 2.100 palavras no prompt; validação aceita 1.500 a 2.250 | Margem para o modelo errar sem nova chamada | Mesma faixa nos dois | `content/` | agente (aceito pelo dono) |
| 25 | `run_scripting` faz a transição de estado; o pipeline só faz commit | Etapa autocontida; padrão das próximas etapas | Transição no pipeline | `content/stage.py` | agente (aceito pelo dono) |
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
| 36 | D5: episódio semanal na segunda às 6h, `America/Sao_Paulo`; período = 7 dias anteriores | Cobre a semana fechada e fica pronto antes do trajeto de segunda | Sexta 18h; domingo 20h | `scheduler/`, `episodes/periods.py` | humano |
| 37 | D9: coleta diária às 23h acumulada em `news_items`; a pesquisa do episódio faz uma última coleta e liga o que está no banco (ADR 0007) | Os feeds guardam só 0,2 a 2,4 dias; sem migration | Coleta a cada 6 h; só coleta semanal | `news/`, `scheduler/` | humano |
| 38 | D9: pré-filtro sem LLM até `NEWS_MAX_ITEMS=450`, com cota por veículo e prioridade para o que mais veículos cobriram (ADR 0007) | Mantém uma chamada de curadoria de ~40 mil tokens, como medido; determinístico e testável | Curadoria em lotes (~250 mil tokens, muda a Fase 4); resumo mais curto | `news/prefilter.py`, `news/stage.py` | humano |
| 39 | P2: trava de execução por episódio com `fcntl.flock` em `LOCKS_DIR` (ADR 0008) | Vale entre a CLI e o servidor (processos diferentes); o SO solta a trava se o processo morrer; sem migration | `threading.Lock` (só no processo); coluna no banco (migration e expiração) | `episodes/locks.py`, `episodes/pipeline.py` | humano |
| 40 | D10: Piper fora do MVP; o `FallbackTTSProvider` fica pronto sem reserva configurada | Menos dependência e ~60 MB de modelo; falha do edge-tts é reprocessada pelo admin | Fase própria depois da 8 | `audio/` | humano |
| 41 | P1: MP3 com WARNING acima de 10 MB e falha acima de 50 MB (já no código da Fase 5) | ~7 MB por episódio; 50 MB é o limite do Telegram | — | `audio/stage.py`, `config.py` | humano |
| 42 | D3: Telegram e feed RSS no MVP; a Fase 7 entrega os dois; cadastro no Spotify depois do deploy (ADR 0009). `AudioStorage` ganha `size(key)` e o `LocalAudioStorage` ganha `path(key)` | Telegram testável sem servidor; o feed reaproveita o MP3. `size` dá o `length` do `enclosure`; `path` permite `FileResponse` com `Range` | Só Telegram; só feed | `distribution/`, `web/feed.py`, `audio/storage.py` | humano |
| 43 | P3: vínculo do Telegram por polling (`getUpdates`) num job a cada 60 s (ADR 0009) | Não exige URL pública antes do deploy | Webhook (só depois da Fase 9) | `distribution/telegram_link.py`, `scheduler/` | humano |
| 44 | D4: só o admin pede episódio manual. P4: `python-multipart` e `itsdangerous` aprovados | Protege as cotas; caminho padrão do FastAPI e do Starlette | Qualquer usuário com limite; cookie assinado à mão | `web/` | humano |
| 45 | D7: hospedagem na VM ARM da Oracle Always Free, cartão só na Oracle com alerta de orçamento de US$ 1; sem cartão no Google Cloud (ADR 0010) | Sobra capacidade, disco persistente, custo zero | Máquina própria com Cloudflare Tunnel; decidir depois | Fase 9 | humano |
| 46 | Um processo `uvicorn` só; feed montado com `xml.etree`; `itunes:duration` estimado pelo tamanho e bitrate; CLI com `argparse` | Agendador no lifespan não pode duplicar; sem dependências novas; sem migration para guardar duração | Vários workers; `feedgen`; `typer`; coluna `duration_seconds` | `web/`, `cli.py` | agente (aceito pelo dono) |
| 47 | `Episode.audio_path` guarda a key do storage (ex.: `techcast-2026-W47.mp3`), não o caminho completo; `run_synthesis` passa a gravar a key | `load`/`size` e `/audio/{key}` usam a key; o banco não guarda caminho da máquina (container). Episódios locais antigos com caminho completo precisam ser reprocessados | Derivar a key na leitura com `Path(audio_path).name` | `audio/stage.py`, `distribution/stage.py`, Fase 7 | humano |
| 48 | `LocalAudioStorage.save` devolve a key, não o caminho completo | Consequência da decisão 47: o valor devolvido vai direto para `audio_path` e serve ao `load` | Manter o caminho e só o `run_synthesis` gravar a key | `audio/storage.py` | agente (implementador) |
| 49 | Catch-up do job semanal na subida: se o último disparo previsto caiu há até 3600 s, agenda uma execução única imediata | O APScheduler com jobs em memória não recupera disparo perdido com o processo desligado (bloqueante da revisão); o `UNIQUE` de `period_key` impede duplicar | Aceitar a limitação e corrigir a spec; jobstore persistente no SQLite | `scheduler/jobs.py` | agente (orquestrador, autorizado pelo dono) |
| 50 | `retry_and_run_episode(session_factory, id, deps, locks_dir)` faz retry e execução dentro da mesma trava; a Fase 8 usa essa função | Clique duplo em "reprocessar" precisa receber `EpisodeBusyError`; `retry_episode` mantém a assinatura | Trava só no `run_episode` | `episodes/pipeline.py`, `cli.py`, Fase 8 | agente (orquestrador + implementador) |
| 51 | CLI ganha `techcast episode resume <id>` para episódio parado num status de etapa ou `pending` | `retry` exige `failed`; sem isso o episódio manual interrompido só voltava pela web | Só pela web (Fase 8) | `cli.py` | agente (orquestrador, autorizado pelo dono) |
| 52 | Coleta diária e `news collect` montam só a fonte (`news/factory.py`), sem o LLM; `collect_news` usa `INSERT ... ON CONFLICT DO NOTHING` | A coleta não pode exigir a chave do Gemini; uma coleta paralela à pesquisa não pode derrubar com `IntegrityError` | Montar todas as deps; capturar `IntegrityError` por item | `news/`, `scheduler/jobs.py` | agente (orquestrador + implementador) |
| 53 | `select_candidates` ganha `coverage_threshold=0.5` opcional; cobertura calculada com índice invertido | O limiar é configurável (`NEWS_COVERAGE_THRESHOLD`); 3.000 itens bem abaixo de 1 s | Comparar todos os pares | `news/prefilter.py` | agente (implementador) |
| 54 | Logs da CLI vão para o stderr; o servidor continua no stdout. Chat ID trocado por `[chat]` em erros de entrega e logs | A saída da CLI é uma linha só no stdout; dado pessoal fora dos logs | — | `cli.py`, `logging.py`, `distribution/stage.py` | agente (implementador) |
| 55 | `edge-tts` movido do grupo `spikes` para as dependências do pacote | Estava só no grupo `spikes` desde a Fase 5; o pacote instalado sem esse grupo (ex.: no container) não teria o TTS | — (dependência já aprovada no ADR 0002) | `pyproject.toml` | agente (orquestrador) |
| 56 | Um `logging.Filter` descarta os registros do logger `httpx` com URL da API do Telegram; exceções e logs do Telegram levam só o tipo do erro | O próprio `httpx` loga em INFO a URL com o token do bot | Baixar o nível do logger `httpx` globalmente | `distribution/telegram.py` | agente (implementador) |
| 57 | `episode_sources` público em `distribution/stage.py`, reaproveitado pelo feed | Uma regra só para "fontes do episódio" | Duplicar a consulta no feed | `distribution/stage.py`, `web/feed.py` | agente (implementador) |
| 58 | Feed omite o item cujo MP3 sumiu do storage; remove caracteres inválidos em XML 1.0 dos textos | Um item ou caractere quebrado invalidaria o feed inteiro | Devolver 500 | `web/feed.py` | agente (implementador + revisor) |
| 59 | `HEAD` em `/feed.xml` e `/audio/{key}`; `/audio/{key}` só serve `*.mp3` (`.tmp` → 404) | Validadores e agregadores de podcast usam HEAD; arquivo em gravação não é servido | — | `web/feed.py` | agente (orquestrador, autorizado pelo dono) |
| 60 | Poller avança o offset só depois de processar o update; chat já vinculado que reenvia `/start` recebe "Você já está cadastrado" | Falha do banco não perde o `/start`; reentrega após reinício não confunde o usuário | Avançar antes; responder a ajuda | `distribution/telegram_link.py` | agente (orquestrador, autorizado pelo dono) |
| 61 | `create_app(settings)` em `web/app.py` e `web/deps.py` com `get_pipeline_deps` e `get_session_factory` | O `SessionMiddleware` é fixado na construção do app; as dependências do pipeline precisam ser trocáveis nos testes | Só `dependency_overrides` | `web/` | agente (escritor-de-testes + implementador) |
| 62 | htmx 2.0.4 vendorizado em `web/static` | Mais simples que CDN com SRI; funciona offline; sem hash para manter | CDN com `integrity` | `web/static` | agente (implementador) |
| 63 | E-mail validado por regex; cadastro com `TELEGRAM_BOT_USERNAME` vazio → 503 sem criar usuário | Evita a dependência `email-validator`; sem bot não há como vincular | `email-validator`; cadastrar sem link | `users/service.py`, `web/routes/` | agente (implementador) |
| 64 | Só links `http(s)` nas fontes: descartados na coleta (WARNING) e filtro `safe_url` nos templates (outros esquemas viram `#`) | XSS por `javascript:`/`data:` vindo de um feed (bloqueante da revisão) | Só o autoescape do Jinja | `news/rss.py`, `web/templating.py` | agente (orquestrador, autorizado pelo dono) |
| 65 | Episódio manual: 409 "Já há um episódio em execução" se já existe manual em `pending` ou etapa; checagem e criação sob um `threading.Lock` | Clique duplo criaria dois episódios, com entregas e cotas em dobro; um processo só (decisão 46) | Aceitar manuais em paralelo | `web/routes/admin.py` | agente (orquestrador, autorizado pelo dono) |
| 66 | Segurança do admin: 5 falhas de login em 5 min → 429 (limite global, em `app.state`); `ADMIN_PASSWORD` >= 12 e `SESSION_SECRET` >= 32 quando preenchidos; POST do admin com `Origin`/`Referer` de outro host → 403, além de `SameSite=lax` | Senha única de ambiente; defesa em profundidade contra CSRF. Trade-off aceito: um terceiro pode travar o login por 5 min; POST sem `Origin` e sem `Referer` passa (navegadores atuais mandam `Origin`). Na Fase 9, o Caddy precisa manter o `Host` | Limite por IP; token CSRF no formulário | `web/auth.py`, `config.py` | agente (orquestrador, autorizado pelo dono) |
| 67 | Risco aceito: o cadastro responde "e-mail já cadastrado", o que permite saber se um e-mail está na base (nunca de quem é) | Previsto na spec da Fase 8; a alternativa exigiria confirmação por e-mail, fora do MVP | Mensagem genérica com confirmação por e-mail | `web/routes/` | agente (orquestrador, autorizado pelo dono) |
| 68 | `/episodios` omite o player quando o MP3 não existe e só usa a key validada; RF02 (pausar) fica ⚠️: só existe no banco, sem tela | Mesmo critério do feed (decisão 58); pausar pela web não estava nas rotas da spec | Tela de pausa (fora do escopo da Fase 8) | `web/` | agente (implementador) |
| 69 | Backup do SQLite por `scripts/backup_db.py` (API `sqlite3.Connection.backup`, biblioteca padrão) chamado pelo cron do host, 7 cópias em `data/backups/` | Sem código novo no pacote; funciona com o agendador desligado; cópia consistente com o banco em uso (WAL) | Job no APScheduler; binário `sqlite3` | `scripts/`, `docs/DEPLOY.md` | agente (implementador) |
| 70 | Imagem `python:3.12-slim-bookworm` com `ffmpeg` e `tzdata`; usuário sem root com UID/GID por build arg (`APP_UID`/`APP_GID`), casando com o dono de `./data` na VM; uvicorn com `--proxy-headers` atrás do Caddy (porta 8000 não publicada); compose força `DATABASE_URL`, `AUDIO_DIR`, `LOCKS_DIR` e `SESSION_HTTPS_ONLY=true`; logs com rotação | Bind mount precisa do mesmo dono; `ZoneInfo` depende do tzdata; esquema https correto atrás do proxy | Volume nomeado; UID fixo | `Dockerfile`, `docker-compose.yml`, `scripts/entrypoint.sh` | agente (implementador + revisor) |
| 71 | DNS: subdomínio gratuito do DuckDNS (escolha final pedida pela spec; limites em `FEASIBILITY.md`) | Gratuito, sem cartão, HTTPS com Let's Encrypt pelo Caddy | Domínio próprio pago; outros DNS dinâmicos | `deploy/Caddyfile`, `docs/DEPLOY.md` | agente (orquestrador, autorizado pelo dono) |
| 72 | Produção temporária numa VM `VM.Standard.E5.Flex` (AMD) da Oracle, paga com o crédito de teste de US$ 300, até 2027-01-20 | Sem capacidade A1 em Chicago; permite validar o projeto no ar sem cobrança no cartão. O destino da D7 (Always Free) continua sendo a preferência | Esperar vaga na A1; Pay As You Go; ir direto para o PC com Tailscale Funnel | `docs/DEPLOY.md`, Fase 9 | humano |
| 73 | Sem botão para enviar um episódio já `published` a quem se vinculou depois; por ora, procedimento manual no `DEPLOY.md` | Caso raro; mudaria a regra de `published` ser terminal (decisão 13) | Botão "enviar a quem ainda não recebeu" no admin | `docs/DEPLOY.md` | humano |
| 74 | Capa em `src/techcast/web/static/cover.jpg` (3000 x 3000), sem o logo do Spotify; a descrição do podcast avisa que roteiro e voz são gerados por IA | Servida pelo próprio app; o logo é marca de terceiro e o feed também vale para outros apps | Capa com o logo do Spotify; hospedar a imagem fora | `web/static`, `.env` da VM | humano |
| 75 | Feed cadastrado no Spotify ainda na VM temporária | O Spotify permite trocar o link do feed depois; com o DuckDNS o endereço pode até continuar o mesmo | Esperar a hospedagem definitiva | Fase 9 | humano |
