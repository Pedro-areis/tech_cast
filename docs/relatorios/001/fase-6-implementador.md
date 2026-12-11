# Fase 6: relatório do implementador

Resultado: `uv run pytest` 324 passam (4 `live` fora da suíte); `ruff check` e `ruff format --check` limpos. O teste live não foi rodado. Nada commitado.

## Arquivos

Novos: `episodes/periods.py`, `episodes/service.py`, `episodes/locks.py`, `episodes/pipeline.py`, `news/collect.py`, `news/prefilter.py`, `news/stage.py`, `distribution/stage.py`, `distribution/factory.py` (`build_distributors` devolve `[]`), `scheduler/__init__.py`, `scheduler/jobs.py`, `cli.py`.
Alterados: `logging.py` (`log_context`, `ContextFilter`, `configure_logging(level, stream=None)`), `config.py` (10 variáveis), `db/base.py` (`as_utc`), `audio/stage.py` e `audio/storage.py` (decisão 47), `web/app.py` (lifespan), `pyproject.toml` (`apscheduler>=3,<4`, `[project.scripts]`), `uv.lock`, `.env.example`, `README.md`, `tests/test_audio_stage.py` (uma asserção: `audio_path == "techcast-2026-W48.mp3"`).

## Dependência

`apscheduler` 3.11.3, licença **MIT** (confirmada no METADATA do pacote); traz `tzlocal` 5.4.5 (MIT). Sem custo, roda no processo.

## Decisões

- **Decisão 47 e `LocalAudioStorage.save`.** `run_synthesis` grava `audio_key(episode)` em `audio_path`. O teste de pipeline `stuck_in_a_stage[distributing]` faz `audio_path = storage.save(...)` e depois exige `published`; com o `save` devolvendo o caminho completo, `load` recusa (`ValueError`). Para a decisão 47 valer de ponta a ponta, `save` passou a devolver a própria `key` (docstring atualizada). Os testes do storage só exigem que a key apareça no retorno. Isto muda o valor de retorno de `AudioStorage.save` (antes "onde ficou"), coerente com a decisão 47; revisar na Fase 7 (`/audio/{key}`).
- **Logs da CLI no stderr.** O teste exige uma linha no stdout; os logs JSON iriam para o mesmo stdout. `configure_logging` ganhou `stream` opcional, e a CLI usa stderr. O servidor continua no stdout.
- **Handler de stdout dinâmico (`_StdoutHandler`).** Resolve `sys.stdout` a cada log; sem isso, o teste de `log_context` (que configura o logging numa fixture) não via a saída no `capsys`. Sem efeito em produção.
- `run_collection_job` devolve `CollectResult(0, 0)` quando a fonte falha (a spec só diz "não propaga").
- `select_candidates` ganhou o parâmetro opcional `coverage_threshold=0.5` (ponto 3 do relatório de testes); `run_research` o repassa. Cobertura calculada com índice invertido (palavra -> notícias), sem comparar todos os pares: 3.000 itens em bem menos de 1 s.
- Datas lidas do SQLite chegam sem fuso: `db.base.as_utc` normaliza (`period_*`, `published_at`) antes de chamar a fonte ou ordenar.
- `run_distribution`: mensagem de erro da `Delivery` e do log tem o chat ID substituído por `[chat]` (o erro de um cliente HTTP pode citá-lo). A etapa só faz `flush`; o commit é do pipeline.
- Job semanal: se a semana já tem episódio (`create_scheduled_episode` devolve `None`), o job não roda nada (a CLI, ao contrário, roda o existente, como pede a spec). Episódio `failed` da semana exige `techcast episode retry`.
- `deps_factory` é chamada a cada execução do job, não na montagem: sem `GEMINI_API_KEY` o servidor sobe e só o job reclama no log (ERROR).
- Fora do escopo / pendente: `news collect` ganhou `--days` (extra, opcional); sem teste (como combinado). Spec, PROJECT.md e critérios de aceite ficam com o orquestrador.

## Conceitos novos

- **APScheduler (`BackgroundScheduler`, `CronTrigger`)** (`scheduler/jobs.py`): biblioteca que executa funções em horários. `BackgroundScheduler` roda numa thread do próprio processo, sem fila nem Redis. `CronTrigger(day_of_week, hour, minute, timezone)` é um horário no estilo cron, no fuso `America/Sao_Paulo`. `misfire_grace_time=3600` (se o processo estava fora no horário, ainda roda se atrasou até 1 h), `coalesce=True` (atrasos acumulados viram uma execução) e `max_instances=1` (nunca duas ao mesmo tempo). `build_scheduler` só monta; `start()` é do lifespan.
- **Lifespan do FastAPI** (`web/app.py`): função assíncrona com `yield`; o que vem antes roda ao ligar a app (cria e inicia o agendador), o que vem depois, ao desligar (`shutdown(wait=False)`). Um worker só, senão os jobs duplicam.
- **`ContextVar` e `logging.Filter`** (`logging.py`): `ContextVar` guarda um valor por fluxo de execução (thread/tarefa); `log_context(episode_id=..., stage=...)` o preenche durante um `with` e restaura ao sair (`set`/`reset` com token). O `ContextFilter`, instalado no handler, copia esses campos para cada registro de log, então até o edge-tts loga com `episode_id` e `stage`, sem mudar `TTSProvider`. O `extra` explícito vence.
- **`contextmanager`** (`@contextmanager` em `log_context` e `episode_lock`): transforma uma função com `yield` num bloco `with`; o que vem depois do `yield` (num `finally`) roda sempre, mesmo com exceção.
- **`fcntl.flock` (trava de arquivo)** (`episodes/locks.py`): trava consultiva do sistema operacional. `LOCK_EX | LOCK_NB` pede exclusividade sem esperar; falhou, levanta `BlockingIOError`, que viramos `EpisodeBusyError`. Vale entre threads e entre processos, e o SO solta a trava se o processo morrer. O arquivo `.lock` nunca é apagado (evita corrida).
- **`sessionmaker` e commit por etapa** (`episodes/pipeline.py`): `sessionmaker` é uma fábrica de sessões; `run_episode` abre a sua própria sessão e dá `commit` antes e depois de cada etapa. Assim outra sessão (ou outro processo) vê o status real, e um processo morto deixa o episódio na etapa em que estava.
- **Rollback + refresh como rede de segurança** (`_run_stage`): após uma exceção, `rollback()` descarta o que ficou pela metade e `refresh()` recarrega o episódio do banco; só então `state.fail` e `commit`. Evita o episódio preso num status de etapa.
- **`IntegrityError` como controle de unicidade** (`episodes/service.py`): o `UNIQUE` de `period_key` faz o banco recusar a segunda criação da semana; capturamos o erro, damos `rollback` (a sessão fica utilizável) e devolvemos `None`. Sem corrida entre "checar" e "inserir".
- **`argparse` e `[project.scripts]`** (`cli.py`, `pyproject.toml`): `argparse` (biblioteca padrão) declara subcomandos (`episode run`, `episode retry`, `news collect`) e argumentos; `techcast = "techcast.cli:main"` faz o `uv` instalar o comando `techcast`, que chama `main()`. O valor devolvido por `main` vira o código de saída.
- **Índice invertido** (`news/prefilter.py`): dicionário palavra -> notícias que a contêm, para achar títulos parecidos sem comparar todos os pares (Jaccard = comuns / união).

## Correções da revisão (volta 1)

Resultado: 340 testes passam (16 novos em `tests/test_phase6_review.py`); `ruff check` e `ruff format --check` limpos.

1. **B1, disparo perdido com o servidor desligado.** `schedule_catch_up` (em `scheduler/jobs.py`), chamada por `build_scheduler` (parâmetro `now`, relógio injetável): se o primeiro disparo do `CronTrigger` semanal a partir de `now - 3600 s` já passou, agenda uma execução única (`DateTrigger`, id `weekly_episode_catch_up`) do mesmo `run_weekly_episode`. O job só começa quando o lifespan chama `start()`. Idempotente pelo `UNIQUE` de `period_key`. Testes: 30 e 59 min depois agenda; 61 min, 2 h, 3 dias e antes do horário, não.
2. O job semanal chama `deps_factory()` antes de criar o episódio (sem órfão `pending`).
3. Coleta diária recebe `source_factory` (no lifespan: `build_news_source`, novo `news/factory.py`), sem montar LLM/TTS; `news collect` e `build_pipeline_deps` usam a mesma factory. Sem `source_factory`, cai na `deps_factory` (compatível com os testes anteriores).
4. `techcast episode resume <id>`: chama `run_episode` (retoma etapa ou `pending`; `failed` devolve 1; inexistente 2). README atualizado.
5. **Retry na trava (Fase 8 reusa).** Forma mais simples: `run_episode` ficou `with episode_lock: _run_locked(...)`, e um novo `retry_and_run_episode(session_factory, id, deps, locks_dir)` faz `with episode_lock: retry_episode(...); _run_locked(...)`. `retry_episode` não mudou. A CLI `retry` usa a nova função; o segundo pedido simultâneo recebe `EpisodeBusyError` (código 2). A Fase 8 deve chamar `retry_and_run_episode`.
6. `collect_news` usa `INSERT ... ON CONFLICT (url) DO NOTHING` (dialetos SQLite e PostgreSQL; `new` = soma de `rowcount`), sem consulta prévia: sem corrida. Outro dialeto cai num caminho consultar-e-inserir. Teste: outra sessão grava a URL durante o `fetch`.
7. Teste live lê a chave por `Settings()` (que lê o `.env`).
Opcionais feitos: `--days >= 1`; `shutdown` em `try/finally` no lifespan; `Settings` valida `SCHEDULE_TIMEZONE` (ZoneInfo) e `SCHEDULE_DAY_OF_WEEK` (`mon`..`sun`, listas e faixas como `mon-fri`). Não feito: `_StdoutHandler.setStream`.
