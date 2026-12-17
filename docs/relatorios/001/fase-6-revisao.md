# Fase 6: revisão (pipeline e agendamento)

Revisor sem acesso à implementação; revisão feita contra a spec (`### Fase 6: pipeline e agendamento`, critérios de aceite da Fase 6, casos de borda, decisão 47) e o `.claude/CLAUDE.md`.

## Veredito: **reprovado** (1 bloqueante)

## Execução

| Comando | Resultado |
|---|---|
| `uv run pytest` | 324 passando, 0 falhando, 4 `live` fora da suíte (3,3 s) |
| `uv run ruff check .` | limpo |
| `uv run ruff format --check .` | 126 arquivos formatados |
| `uv run techcast --help` | entrada `[project.scripts]` funciona |
| sonda do APScheduler (script descartável em `/tmp`, fora do repo) | confirma o bloqueante B1 abaixo |

## Bloqueante

### B1. O job semanal não roda ao voltar quando o servidor estava desligado no horário
`src/techcast/scheduler/jobs.py:187-200` (e `src/techcast/web/app.py:22-28`).

O contrato (spec, linhas 316-317) diz: "`misfire_grace_time=3600` e `coalesce=True` (servidor desligado no horário: roda ao voltar, se for dentro de 1 h, e uma vez só)". O mesmo está nos casos de borda do pipeline: "servidor desligado no horário do job (roda ao voltar, se for dentro de 1 h)". Os parâmetros estão no código, mas **não produzem esse comportamento**. O agendador usa o `MemoryJobStore` (padrão) e é montado do zero a cada subida. No `add_job`, o APScheduler 3 calcula `next_run_time = trigger.get_next_fire_time(None, now)`, que é sempre um horário **futuro**. O disparo perdido nunca entra na fila. O `misfire_grace_time` só vale para um disparo atrasado com o processo vivo (thread travada, máquina suspensa), não para um servidor que estava desligado.

Reprodução (APScheduler 3.11.3 do projeto): montar um `BackgroundScheduler` com um `CronTrigger` para 5 minutos atrás, com `misfire_grace_time=3600, coalesce=True`, e chamar `start()`. Resultado observado:
```
agora 2026-12-11T00:21:30-03:00  perdido 2026-12-11T00:16:00-03:00
proximo disparo: 2026-12-18 00:16:00-03:00   # pulou uma semana; o job não roda
```
Efeito real: se o servidor reiniciar entre 6h e 7h de segunda (deploy, queda, reinício da VM na Fase 9), a semana fica sem episódio, sem aviso. Nenhum teste cobre isso: `test_weekly_job_misfire_coalesce_and_single_instance` só confere os atributos.

Como corrigir (escolher; se mudar o contrato, registrar a decisão na spec):
- **(a) Recuperação na subida** (sugestão: simples, sem dependência, idempotente graças ao `UNIQUE` de `period_key`): no `build_scheduler`, ou no lifespan depois do `start()`, calcular o último disparo do `CronTrigger` antes de `now`. Se ele caiu há no máximo `misfire_grace_time` segundos, agendar `run_weekly_episode` uma vez com `next_run_time=now` (ou `DateTrigger`). O `create_scheduled_episode` devolve `None` se a semana já tem episódio, então não há risco de duplicar. Teste: um "agora" injetado 30 min depois do horário agenda o job; 2 h depois, não agenda.
- (b) `SQLAlchemyJobStore` no SQLite: persiste o `next_run_time`, mas faz pickle dos `args` (`Settings`, `sessionmaker`, função de fábrica) e exige cuidado com `replace_existing`. Mais frágil.
- (c) O dono aceita a limitação: corrigir o contrato e o caso de borda na spec, e registrar no "Registro de decisões".

## Recomendados

1. **Episódio agendado pode ficar `pending` para sempre se as dependências falharem.** `scheduler/jobs.py:149-157`: o episódio é criado e commitado antes do `deps_factory()`. Se `build_pipeline_deps` levantar (ex.: falta a `GEMINI_API_KEY`, `feeds.toml` inválido), o episódio fica `pending`, e as próximas execuções do job veem `None` e não fazem nada. Monte `deps = deps_factory()` antes de `create_scheduled_episode`.
2. **A coleta diária depende do LLM e do TTS.** `scheduler/jobs.py:171`: `deps_factory().news_source` monta todas as dependências, inclusive o LLM. Sem a chave do Gemini, a coleta diária também falha, sem precisar dele. Sugestão: um `source_factory` próprio ou `RssNewsSource.from_settings(settings)` direto.
3. **A CLI não tem como retomar um episódio parado num status de etapa** (processo morto). `cli.py:83-86`: `episode retry` exige `failed` (`InvalidTransitionError`, saída 1), e o job semanal ignora o episódio existente (`jobs.py:154-156`). O `run_episode` retoma corretamente (critério atendido e testado), mas para um episódio manual ou de uma semana passada não há comando que o chame. Sugestão: `retry` aceitar um status de etapa e chamar só `run_episode`, ou um `episode resume <id>`. Vale decidir antes da Fase 8 (botão "reprocessar").
4. **O `retry_episode` roda fora da trava.** `cli.py:84-86`: a transição `failed → etapa` é commitada antes de `episode_lock`. Hoje o efeito é pequeno, mas a Fase 8 pede, para o clique duplo em "reprocessar", que "o segundo recebe 'já em execução'". Com a ordem atual, o segundo clique recebe `InvalidTransitionError`. Sugestão: fazer o retry dentro da trava (ex.: um `run_episode(..., retry=True)` ou um helper que tranca, faz o retry e roda).
5. **`news collect` concorrente com a pesquisa pode inserir a mesma URL duas vezes.** `news/collect.py:37-57` faz "consultar e depois inserir". Se duas sessões inserem a mesma URL nova, o segundo commit leva `IntegrityError`. Na pesquisa, a rede de segurança falha o episódio ("erro inesperado: IntegrityError"); no job diário, a coleta inteira se perde. A probabilidade é baixa (23h contra 6h), mas é possível com a CLI. Sugestão: `sqlite.insert(...).on_conflict_do_nothing(index_elements=["url"])`.
6. **O teste `live` pula com a chave só no `.env`.** `tests/test_pipeline_live.py:17`: o `skipif` lê só `os.environ`; o `Settings` lê o `.env`. Quem guarda a chave no `.env` (o caso do dono) vê o teste ser pulado em silêncio.

## Opcionais

- `cli.py:49`: `--days` aceita 0 ou negativo, o que gera um período vazio e uma falha em `researching` com a mensagem "nenhuma notícia". Além disso, um erro de argumento do `argparse` sai com código 2, o mesmo de "ocupado/inexistente". Use um `type=` positivo e documente o código 2 do argparse.
- `web/app.py:30-33`: o `shutdown` não está num `try/finally` em volta do `yield`.
- `config.py`: `schedule_timezone` e `schedule_day_of_week` sem validação. Um fuso errado só falha na subida do agendador ou na CLI, não ao carregar o `Settings`.
- `_StdoutHandler` (`logging.py:67-78`) pula o `StreamHandler.__init__` e expõe `stream` só para leitura. Funciona, mas um `setStream()` futuro quebraria. Está documentado.

## Critérios de aceite (Fase 6)

| # | Critério | Situação | Prova |
|---|---|---|---|
| 1 | `scheduled_period`: segunda 6h SP, UTC, ISO, virada do ano (W53/W01) | atendido | `tests/test_periods.py` (inclui domingo 22h local = semana anterior) |
| 2 | `collect_news` não duplica; o job não propaga | atendido | `tests/test_news_collect.py` |
| 3 | `select_candidates`: limite, determinismo, veículo pequeno inteiro, cobertura primeiro, 3.000 em < 5 s | atendido | `tests/test_news_prefilter.py` |
| 4 | `run_research`: período, limite, fonte falha → WARNING, zero → failed sem vínculos, sem duplicar no reprocessamento | atendido | `tests/test_news_stage.py` |
| 5 | `pending → published` com fakes | atendido | `test_pending_episode_goes_to_published_with_all_artifacts` |
| 6 | Falha no TTS → `failed/synthesizing`; o retry não chama a pesquisa nem o LLM | atendido | `test_tts_failure_then_retry_resumes_...` |
| 7 | Exceção inesperada em qualquer etapa → `failed` com etapa e "erro inesperado" | atendido | teste parametrizado nas 4 etapas |
| 8 | Episódio parado num status de etapa retoma dela | atendido (no `run_episode`; ver R3 sobre o caminho operacional) | `test_episode_stuck_in_a_stage_status_resumes_from_it` |
| 9 | Segunda criação agendada → `None`, sem linha | atendido | `tests/test_episode_service.py` |
| 10 | Duas threads e um subprocesso → `EpisodeBusyError` sem mexer no banco | atendido | `test_pipeline.py` e `test_episode_locks.py` |
| 11 | Status gravado antes e depois de cada etapa (lido de outra sessão) | atendido | `test_status_is_committed_before_and_after_each_stage` |
| 12 | Logs de dentro do provedor com `episode_id` e `stage` | atendido (lê o stdout JSON, mais forte que o `caplog`) | `test_logs_from_inside_a_provider_...`, `test_log_context.py` |
| 13 | Entregas: pausados/sem chat, falha individual, reenvio, zero → published | atendido | `tests/test_distribution_stage.py` |
| 14 | CLI `--manual` com `SCHEDULER_ENABLED=false`; códigos 0, 1, 2 | atendido | `tests/test_cli.py` |
| 15 | Triggers semanal/diário e próximo disparo; desligado não inicia | atendido (mas ver B1: o comportamento de misfire prometido no contrato não existe) | `tests/test_scheduler.py` |
| 16 | Teste `live` manual com tokens registrados | **pendente**: não rodado (o relatório do implementador declara isso) | `tests/test_pipeline_live.py` (ver R6) |

**15 de 16 atendidos**; o 16 depende de rodar com as chaves reais.

## Verificações de contrato e regras

- Nomes e assinaturas batem com a spec. Extensões compatíveis: `select_candidates(..., coverage_threshold=0.5)`, `configure_logging(level, stream=None)`, `news collect --days`. Todas aparecem no relatório do implementador.
- Decisão 47: `run_synthesis` grava a key, e `LocalAudioStorage.save` passou a devolver a key. A mudança de semântica do retorno de `AudioStorage.save` foi reportada; revisar na Fase 7.
- Trava: `flock` num descritor próprio por chamada exclui threads e processos; o arquivo nunca é apagado; `LOCK_NB`. Correto.
- Rede de segurança: `rollback` → `refresh` → `state.fail(..."[:500])` → `commit` → `logger.exception`. Cobre a exceção no commit de antes e no de depois. Correto.
- Idempotência: o `UNIQUE` com `IntegrityError` → `rollback` → `None`, sem checagem prévia (sem corrida).
- Fuso/ISO: a semana é tirada do horário local (domingo 22h em SP = semana anterior); a subtração de 7 dias é no relógio de parede.
- Dados pessoais: `run_distribution` troca o chat ID por `[chat]` na `Delivery` e no log, e loga só o `user_id`. A chave do Gemini vai no header (`x-goog-api-key`), então não aparece em mensagens de erro de URL.
- Testes sem rede: fakes e `tmp_path`; o `conftest` desliga o agendador (`autouse`); o teste `live` está marcado.
- `.env.example`, `README.md` e `pyproject.toml` foram atualizados. A spec ganhou só a linha da decisão 47 (registro). Não há mudança fora do escopo além das já reportadas.

---

## Re-revisão (volta 1)

### Veredito: **aprovado**

| Comando | Resultado |
|---|---|
| `uv run pytest` | 340 passando, 0 falhando, 4 `live` fora da suíte |
| `uv run ruff check .` e `ruff format --check .` | limpos (129 arquivos) |
| sonda descartável em `/tmp`: `DateTrigger` com `run_date` no passado, `start()` 1,5 s depois | o job roda (a recuperação funciona com o atraso real entre `build_scheduler` e `start()`) |

### B1: resolvido
`scheduler/jobs.py:118-151` (`schedule_catch_up`, chamada em `build_scheduler:114`). O primeiro disparo a partir de `now - 1 h` é calculado; se já passou, a função agenda um `DateTrigger` único (`weekly_episode_catch_up`). Os testes cobrem 30 e 59 min (agenda) e 61 min, 2 h, 3 dias e -1 min (não agenda).

Duplicação com o disparo normal: não ocorre. O `next_run_time` do cron é calculado no `start()`, depois do `now` do catch-up, então o cron já aponta para a semana seguinte. Mesmo que os dois rodassem juntos, o `UNIQUE` de `period_key` faz o segundo `create_scheduled_episode` devolver `None`; o teste `test_catch_up_runs_the_weekly_job_once...` confirma isso.

Janela residual desprezível: subir em 05:59:59,9 e dar `start()` depois das 06:00:00 perde o disparo, porque o catch-up vê o horário no futuro e o cron já calcula a semana seguinte. Opcional.

### Recomendados da volta anterior
1. Dependências antes do episódio (`jobs.py:38`): resolvido e testado.
2. Coleta diária só com a fonte (`source_factory`, `news/factory.py`, lifespan): resolvido e testado. Sem `source_factory`, o código cai no padrão antigo, que é compatível.
3. `episode resume <id>`: resolvido; códigos 0, 1 e 2 testados.
4. Retry dentro da trava (`pipeline.py`, `retry_and_run_episode`): resolvido. A trava é adquirida antes do `retry_episode`, e o `_run_locked` roda sem readquiri-la, então não há autobloqueio. Um id inexistente levanta `EpisodeNotFoundError` dentro da trava (código 2); o único efeito é criar um `.lock` vazio, inofensivo. O segundo pedido simultâneo recebe `EpisodeBusyError` e o episódio continua `failed` (testado).
5. `ON CONFLICT (url) DO NOTHING` (`news/collect.py:36-57`): resolvido. `new` soma o `rowcount` (0 quando ignorado), inclusive para URLs repetidas no mesmo lote. O `default=utc_now` de `collected_at` é aplicado pelo Core. Há teste com outra sessão gravando durante o `fetch`. É um `INSERT` por item (até ~3.000), o que é aceitável no SQLite.
6. Teste `live` lê a chave via `Settings()`: resolvido.
Opcionais também feitos: `--days >= 1`, `try/finally` no lifespan e validação de `SCHEDULE_TIMEZONE`/`SCHEDULE_DAY_OF_WEEK`.

### Restante
- Critério 16 (teste `live` manual com tokens registrados) continua **pendente**: depende de rodar com as chaves reais. Não é defeito de código, mas a fase só pode ser marcada concluída depois dele.
- Opcional novo: um episódio que morre no meio da execução na segunda de manhã não é retomado pelo catch-up nem pelo job (o episódio existe, então o job não faz nada); o caminho de retomada é `techcast episode resume`. Isso está coerente com a spec.

Critérios de aceite: 15 de 16 atendidos (falta o 16, `live`).
