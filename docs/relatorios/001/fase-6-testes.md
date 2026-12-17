# Fase 6: testes (TDD)

Comando: `uv run pytest` (a suíte padrão exclui `live`). Estado atual: 223 passam (os da Fase 5 e antes), 101 novos falham (92 FAILED + 9 ERROR), todos por funcionalidade ausente (`ModuleNotFoundError` de `techcast.episodes.periods|service|locks|pipeline`, `techcast.news.collect|prefilter|stage`, `techcast.distribution.stage`, `techcast.scheduler`, `techcast.cli`; `log_context` e `Settings.scheduler_enabled` inexistentes). Nada quebrou na coleta.

## Arquivos

| Arquivo | Cobre |
|---|---|
| `tests/test_periods.py` | `scheduled_period`: segunda 6h SP, fuso local para a semana, `2026-W53`, `2027-W01`, naive -> ValueError |
| `tests/test_episode_service.py` | `create_scheduled_episode` (commit, 2a chamada -> None e sessão ainda usável), `create_manual_episode`, `retry_episode` (+ `InvalidTransitionError`, `EpisodeNotFoundError`) |
| `tests/test_news_collect.py` | `collect_news` (sem duplicar/sobrescrever, flush sem commit), `run_collection_job` (janela, commit, ERROR sem propagar) |
| `tests/test_news_prefilter.py` | `select_candidates`: limite, determinismo, veículo pequeno inteiro + sobra, cota, cobertura antes de data, desempate por data/id, 3.000 itens < 5 s |
| `tests/test_news_stage.py` | `run_research`: só notícias do período, `max_items`, fonte falha -> WARNING e segue, zero -> `failed/researching`, reprocessar não duplica, log com contadores, status errado, `ResearchOptions.from_settings` |
| `tests/test_distribution_stage.py` | `run_distribution`: `EpisodeToSend`, pausados/sem chat, falha individual, sem vazar chat ID, reenvio só dos não `sent`, zero destinatários, canal sem distributor (WARNING), áudio ausente |
| `tests/test_episode_locks.py` | `episode_lock`: cria pasta, arquivo permanece, `EpisodeBusyError` imediato, threads, subprocesso (e solta ao morrer) |
| `tests/test_log_context.py` | `log_context`: campos no JSON do stdout, aninhamento, `extra` explícito vence, restauração |
| `tests/test_pipeline.py` | `run_episode`: `pending -> published`, no-op/failed, falha de TTS + retry sem refazer pesquisa/LLM, exceção inesperada nas 4 etapas, retomada de status de etapa, status gravado por outra sessão, `episode_id`/`stage` nos logs do provedor, trava (thread e subprocesso), `PipelineDeps`, `build_pipeline_deps` |
| `tests/test_cli.py` | `episode run --manual [--days]`, `retry`, `run` repetido na semana, códigos 0/1/2 |
| `tests/test_scheduler.py` | triggers semanal (seg 6h SP, próximo disparo 2026-12-14 06:00) e diário (23h), misfire 3600/coalesce/max_instances, variáveis, diário desligável, não inicia no build, jobs com fakes e erros absorvidos, lifespan liga/desliga |
| `tests/test_config_phase6.py` | padrões das variáveis, `.env.example`, `pyproject` (apscheduler e `techcast = "techcast.cli:main"`) |
| `tests/test_pipeline_live.py` | `@pytest.mark.live`: CLI manual com provedores reais (manual; anotar tokens da curadoria) |

Apoio: `tests/lazy.py` (import preguiçoso: cada teste falha sozinho em vez de derrubar a coleta; o `apscheduler` só é importado por `techcast.scheduler`, nunca pelos testes), `tests/pipeline_world.py` (cenário com fakes), `tests/helpers.py`. Em `tests/conftest.py`: fixture `session_factory` (SQLite em arquivo, para threads e várias sessões) e autouse `SCHEDULER_ENABLED=false` + `get_settings.cache_clear()`. `FakeDistributor` ganhou `episodes` (guarda o `EpisodeToSend` recebido).

## Pontos de injeção que o implementador precisa respeitar (nomes no módulo)

- `techcast.cli`: `get_settings`, `SessionLocal` (fábrica de sessões) e `build_pipeline_deps(settings)`; `main(argv)` devolve o código ou levanta `SystemExit`. Saída: uma linha com o id e o status final.
- `techcast.web.app`: `get_settings` e `build_scheduler` (substituídos pelo teste do lifespan; `shutdown(wait=False)`).
- `techcast.episodes.pipeline`: `run_research` importado no módulo (um teste o substitui para forçar exceção inesperada na etapa `researching`, já que erro da fonte lá vira WARNING).
- `deps_factory` do `build_scheduler` é um callable sem argumentos que devolve `PipelineDeps`; o job lê `settings.locks_dir`. Os jobs são chamados como `job.func(*job.args, **job.kwargs)`.
- `EpisodeNotFoundError` em `techcast.episodes.service`; `EpisodeBusyError`/`episode_lock` em `techcast.episodes.locks`; `CollectResult`/`collect_news`/`run_collection_job` em `techcast.news.collect`.

## Critérios ambíguos ou desviados da spec

1. **`audio_path` x `AudioStorage.load` (provável bug da spec).** `LocalAudioStorage.save` devolve o caminho completo e `episode.audio_path` guarda isso, mas `load(key)` recusa caminho (só aceita key sem barra). A spec manda `storage.load(audio_path)`. Os testes de pipeline usam `LocalAudioStorage` de verdade e exigem `published` com o MP3 entregue; o implementador deve resolver (ex.: `load(audio_key(episode))`), sem mudar o contrato dos testes unitários (neles `audio_path == audio_key`).
2. **Logs com `caplog` (critério de aceite):** `configure_logging` troca os handlers do raiz, então o teste lê o JSON do stdout (`capsys`) depois de `configure_logging`. Equivalente e independente de onde o `Filter` é instalado.
3. `select_candidates(items, max_items)` não recebe o limiar de cobertura (só `ResearchOptions` o tem). Os testes usam o padrão 0,5; o implementador pode acrescentar um parâmetro opcional.
4. Datas voltam sem fuso do SQLite; os testes comparam com `tests/helpers.utc`. O código deve tratar `published_at` e `period_*` lidos do banco como UTC.
5. `news collect` (CLI) não tem teste: a spec não diz de onde vem a fonte, e não é critério de aceite.
6. O teste live é manual e não roda na suíte padrão.
