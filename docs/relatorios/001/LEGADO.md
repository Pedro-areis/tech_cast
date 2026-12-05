# Spec 001: fases anteriores ao fluxo `/planejar` + `/executar`

As Fases 0 a 4 foram implementadas antes de o projeto adotar o fluxo de spec e subagentes. Por isso esta pasta não tem os relatórios `fase-N-*.md` delas. O `/executar` deve tratar essas fases como já concluídas (a Fase 4 aguarda só o aceite do dono) e começar pela Fase 5.

Onde está o histórico:

| Fase | Entrega | Onde ver |
|---|---|---|
| 0 | Fundação: `uv`, ruff, pytest, config, logging, `/health`, Alembic | branch `fase-0-fundacao` |
| 1 | Spikes de feeds, Gemini e TTS; ADRs 0002 a 0004 | `spikes/`, branch `fase-1-spikes` |
| 2 | Modelos, migrations, máquina de estados, interfaces e fakes (ADR 0005) | PR #2 |
| 3 | `RssNewsSource`, normalização e deduplicação | PR #3 |
| 4 | Provedor Gemini, curadoria, roteiro e `run_scripting` (ADR 0006) | branch `fase-4-curadoria-e-roteiro` (commit `58ed218`) |

O diário de sessões dessas fases (decisões, medições de tokens, achados) está em [`docs/historico/TASKS-fases-0-a-4.md`](../../historico/TASKS-fases-0-a-4.md). As decisões que continuam valendo foram copiadas para o "Registro de decisões" da spec.
