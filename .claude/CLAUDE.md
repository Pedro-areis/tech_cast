# TechCast: instruções para agentes de IA

O TechCast gera, toda semana, um podcast em português brasileiro com as principais notícias de tecnologia: coleta notícias, usa um LLM para curadoria e roteiro, converte em áudio com TTS e distribui o episódio. Ele **não** é uma plataforma de streaming, não personaliza episódios por usuário e não usa IA fora das etapas de curadoria e roteiro.

Responda ao usuário em português brasileiro.

Leia antes de trabalhar:
- [docs/PROJECT.md](../docs/PROJECT.md): problema, requisitos e definições do domínio.
- [docs/specs/001-mvp-podcast-semanal.md](../docs/specs/001-mvp-podcast-semanal.md): **a spec do projeto**, com o plano de implementação em fases, contratos, decisões em aberto e o registro de decisões. Comece a sessão pela seção "Estado da execução".
- `docs/relatorios/001/`: relatórios de cada fase executada (implementação, testes, revisão) e o `RESUMO.md` final.
- [docs/FEASIBILITY.md](../docs/FEASIBILITY.md): análise de custo e limites de cada provedor externo. Consulte antes de mexer em qualquer integração.

## Troca de bastão
O estado do projeto mora na spec e nos relatórios, não na conversa. Ao terminar uma fase, ou antes de encerrar uma sessão com trabalho pela metade:
- atualize a tabela "Estado da execução" da spec (status, branch, bloqueio);
- registre na tabela "Registro de decisões" da spec toda decisão tomada (pelo dono ou por um agente), e mova para lá o que saiu de "Decisões em aberto";
- se a fase ficou pela metade, deixe no relatório da fase (`docs/relatorios/001/fase-N-*.md`) o que falta e o próximo passo.

Motivo: outra pessoa ou outro agente precisa continuar sem o histórico da conversa.

## Regras de trabalho (definidas pelo dono do projeto)
1. **Explique o FastAPI e o ecossistema Python em profundidade.** O dono do projeto nunca trabalhou com FastAPI. Ao introduzir um conceito novo (injeção de dependências com `Depends`, modelos Pydantic, sessões do SQLAlchemy, migrations do Alembic, `async`/`await`, lifespan), explique o que é, por que foi usado e como se encaixa no resto. Ele quer entender o código, não só recebê-lo.
2. **Nomes no código em inglês** (variáveis, classes, rotas, tabelas). Textos de interface, roteiros e mensagens ao usuário em português brasileiro.
3. **Git automatizado, com limites.** O agente pode criar branches, commitar e fazer push (decisão 27 da spec). Política:
   - uma branch por fase da spec, `fase-N-<slug-curto>`, criada a partir da `main` se a fase anterior já foi mergeada, ou da branch da fase anterior se ainda não foi;
   - commit só com a fase aprovada pelo revisor, `uv run pytest` e `uv run ruff check . && uv run ruff format --check .` passando; commits pequenos e coesos em Conventional Commits, em inglês (`feat(audio): ...`, `test(audio): ...`, `docs: ...`), como no histórico;
   - `git push -u origin <branch>` ao fim de cada fase;
   - **nunca**: commit direto na `main`, merge, `push --force`, reescrever histórico já enviado, abrir ou mergear PR. PR e merge são do dono.
   - Nunca commitar `.env`, `data/`, áudios ou saídas de `spikes/out/` (já estão no `.gitignore`; confira o `git status` antes de `git add`).
4. **Toda mudança vem com o porquê.** Decisões de arquitetura são consultadas antes de implementar (no `/planejar`, ou como pergunta devolvida pelo subagente durante o `/executar`).
5. **Na dúvida, pergunte e apresente trade-offs.** Decisões aprovadas viram ADRs em `docs/adr/`.
6. **Custo zero recorrente.** Nenhuma integração nova sem verificar o preço e os limites do plano gratuito e registrar em `docs/FEASIBILITY.md`. Não presuma que um serviço é gratuito.
7. **Limite do Claude Pro.** A conta Claude Pro do dono é de trabalho. Se alguma etapa automática for usar o Claude (via `claude -p`), ela não pode passar de ~10% do limite semanal do plano. Meça e informe antes de adotar.

## Forma de trabalho: `/planejar` → spec → `/executar`

O projeto é desenvolvido pelo fluxo das skills `/planejar` e `/executar` (globais, em `~/.claude/skills/`) e dos subagentes `escritor-de-testes`, `implementador`, `revisor` e `documentador` (em `~/.claude/agents/`).

1. **Planejar** (`/planejar 001 <o que decidir>`): fecha decisões em aberto e contratos, conversando com o dono. Resultado: a spec atualizada. Decisão de arquitetura aprovada vira também um ADR.
2. **Executar** (`/executar docs/specs/001-mvp-podcast-semanal.md [fase N] [sem-pausas]`): o orquestrador roda, para cada fase, testes → implementação → revisão → correção, e depois o commit e o push (regra 3).
3. **Fase bloqueada** por decisão em aberto: o orquestrador para e leva a pergunta ao dono (ou sugere voltar ao `/planejar`). Nunca escolha a opção sugerida sozinho.
4. **Tarefa pequena** (bugfix, ajuste de 1 ou 2 arquivos): pode ser feita direto na sessão, sem o fluxo; registre a decisão na spec se houver.

Siga a ordem das fases da spec. Fase só começa com as dependências dela concluídas e sem decisões em aberto que a bloqueiem.

### Convenções de documentação (seguidas por todos os agentes)
- Spec: `docs/specs/<id>-<slug>.md`. Este projeto tem uma spec só, a `001`; novas specs só para demandas fora do MVP.
- Relatórios: `docs/relatorios/<id>/fase-N-testes.md`, `fase-N-implementador.md`, `fase-N-revisao.md` e, no fim, `RESUMO.md`.
- O relatório do `implementador` tem uma seção **"Conceitos novos"** (regra 1): cada conceito de FastAPI, SQLAlchemy, Alembic, Pydantic, asyncio etc. usado pela primeira vez, com o que é, por que foi usado e onde está no código. O orquestrador lista os títulos desses conceitos no relatório de fase ao dono.
- Ao concluir uma fase, o orquestrador atualiza na spec o "Estado da execução" e os critérios de aceite, e no `docs/PROJECT.md` a coluna de status dos RFs atendidos.
- Comandos, variáveis de ambiente e dependências de sistema novas vão para o `README.md` e o `.env.example`.
- Histórico anterior ao fluxo (Fases 0 a 4): `docs/historico/TASKS-fases-0-a-4.md` e `docs/relatorios/001/LEGADO.md`. Só leitura.

## Estrutura e stack
Stack aprovada: Python 3.12, FastAPI, SQLAlchemy 2 + Alembic, SQLite, Jinja2 + HTMX, APScheduler, `uv`, `ruff`, `pytest`. Versões exatas ficam no `pyproject.toml` (Fase 0).

Estrutura planejada (monólito modular, um pacote por responsabilidade):

```
src/techcast/
  config.py          # Settings (pydantic-settings), lidas do ambiente
  db/                # engine, sessão, base dos modelos
  users/             # User Management
  news/              # News Research: NewsSource (interface) + implementações
  content/           # AI Content Generation: LLMProvider (interface), prompts
  audio/             # Audio Generation: TTSProvider (interface), montagem do MP3
  episodes/          # Episode Management: modelos, máquina de estados, pipeline
  distribution/      # Distribution: Distributor (interface) + canais
  scheduler/         # agendamento semanal
  web/               # rotas FastAPI e templates
migrations/          # Alembic
tests/
spikes/              # scripts descartáveis da Fase 1, fora do pacote
docs/
```

Regra de dependência: módulos de domínio não importam `web/`. Integrações externas só são acessadas através das interfaces (`NewsSource`, `LLMProvider`, `TTSProvider`, `AudioStorage`, `Distributor`).

## Comandos
Validados na Fase 0 (o `uv` foi instalado com `pipx install uv`; no WSL fica em `~/.local/bin`).

```bash
uv sync                                   # instalar dependências
uv run pytest                             # testes
uv run pytest -m live                     # testes que chamam serviços reais (fora da suíte padrão)
uv run ruff check . && uv run ruff format --check .
uv run ruff format .                      # formatar
uv run alembic upgrade head               # aplicar migrations
uv run alembic revision --autogenerate -m "msg"   # nova migration
uv run fastapi dev src/techcast/web/app.py   # servidor de desenvolvimento; GET /health
```

## Regras técnicas obrigatórias
- **Provedores atrás de interfaces.** Trocar Gemini por outro LLM, ou o provedor de TTS, deve exigir só uma nova implementação e uma variável de ambiente.
- **Testes nunca chamam APIs reais.** Use fakes das interfaces e fixtures gravadas (RSS, respostas do LLM). Chamadas reais só em `spikes/` ou em testes marcados `@pytest.mark.live`, fora da suíte padrão.
- **Idempotência do episódio semanal.** Cada episódio agendado tem uma chave única de período (semana ISO, ex.: `2026-W45`) com restrição `UNIQUE` no banco. Uma segunda execução do agendador na mesma semana não cria outro episódio.
- **Status persistido por etapa.** O pipeline grava o status antes e depois de cada etapa (pesquisa, roteiro, áudio, distribuição). Uma falha registra a etapa e o erro, e o reprocessamento retoma da etapa que falhou, sem refazer as anteriores.
- **Rastreabilidade.** Toda notícia usada num roteiro fica ligada ao episódio com URL, veículo e data de publicação. Um roteiro sem fontes é inválido e não segue para o TTS.
- **Saída do LLM é validada.** O roteiro vem em JSON validado por modelo Pydantic. Saída inválida conta como falha da etapa, com novas tentativas limitadas.
- **Banco:** toda mudança de schema é uma migration nova do Alembic. Nunca edite uma migration já aplicada.
- **Segredos só em variáveis de ambiente.** `.env` fica fora do git; `.env.example` lista as variáveis sem valores. Nunca registre tokens ou chaves em log.
- **Dados de usuários:** e-mail e chat ID do Telegram são dados pessoais. Não aparecem em páginas públicas nem em logs.
- **Logs no stdout**, em formato estruturado, com o ID do episódio e a etapa.
- **Simplicidade:** nada de Celery, Redis, filas ou microsserviços sem necessidade demonstrada e aprovada.

## Deploy
Containerização e servidor remoto ficam para a última fase. Até lá, o código só precisa estar pronto para container: configuração por variáveis de ambiente, logs no stdout, caminho do banco e da pasta de áudio configuráveis, nenhum caminho absoluto da máquina local.

## Fora do escopo
Monetização, streaming próprio, permissões complexas, IA em outras etapas, personalização por usuário, app mobile, episódios diários, vídeo, treino de modelos. Não implemente sem autorização explícita.

## ADRs
Registre em `docs/adr/NNNN-titulo-curto.md` com: Contexto, Decisão, Alternativas consideradas (com trade-offs), Consequências e Status. Escreva só depois da aprovação do dono do projeto.
