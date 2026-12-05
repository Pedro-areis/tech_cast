# Tarefas (arquivado)

> **Arquivado em 2026-12-05.** Este era o backlog do projeto até a Fase 4. O plano agora está na spec [`docs/specs/001-mvp-podcast-semanal.md`](../specs/001-mvp-podcast-semanal.md), executada com `/executar`. Os links relativos abaixo apontam para a pasta antiga (`docs/`). Não edite este arquivo.

Backlog do TechCast em fases. Cada tarefa segue o ciclo do `.claude/CLAUDE.md` e só avança com validação. Requisitos (RFxx) em [PROJECT.md](PROJECT.md); custos e limites em [FEASIBILITY.md](FEASIBILITY.md).

Status: ⬜ não iniciada · 🔄 em andamento · ✅ concluída

## Estado atual

- **Atualizado em:** 2026-12-03
- **Sessão de 2026-12-03/04 (Fase 4):** Fase 3 aceita (PR #3 mergeado). O dono escolheu `httpx` direto (ADR 0006) e pediu para seguir a Fase 4 inteira, parando só em decisão de arquitetura nova. Fase 4 implementada na branch `fase-4-curadoria-e-roteiro` (criada pelo agente; **nada commitado**: commits e push com o dono). Entregue:
  - `content/gemini.py`: `GeminiLLMProvider` (chave no cabeçalho `x-goog-api-key`, novas tentativas em 429/500/502/503/504/timeout com espera dobrando a partir de `LLM_RETRY_WAIT`, falha imediata em 400/401/403/404, `LLMError`). `content/factory.py`: `build_llm_provider` monta o `FallbackLLMProvider` se `LLM_FALLBACK_MODEL` estiver definido. Novas variáveis no `config.py` e no `.env.example` (`LLM_*`, `SCRIPT_MIN_WORDS`, `SCRIPT_MAX_WORDS`); a chave é `SecretStr`.
  - `content/schemas.py` (modelos Pydantic `Curation` e `Script`, que também viram o `responseJsonSchema`), `content/prompts.py` (curadoria e roteiro) e `content/generation.py` (as duas chamadas, cada uma com até `LLM_INVALID_OUTPUT_RETRIES`=2 novas tentativas, anexando ao prompt os motivos da recusa). A validação do roteiro cobre: abertura e encerramento, toda pauta coberta, pauta inexistente, faixa de palavras e trecho de 12+ palavras copiado de uma matéria. Ids inventados ou repetidos na curadoria são descartados sem nova chamada.
  - `content/stage.py`: `run_scripting(episode, llm)`. Em sucesso, grava `Episode.script`, as `Story` (na ordem de fala), o `story_id` de cada notícia usada e a categoria no `NewsItem`, e avança para `synthesizing`. Em falha, chama `state.fail` (`failed` em `scripting`) sem gravar nada do roteiro. Não faz commit (papel do pipeline). Reprocessar substitui as pautas antigas.
  - Testes: 135 passam, ruff limpo, `alembic check` limpo, sem migration nova. Respostas reais gravadas em `tests/fixtures/llm/gemini_week.json` (das notícias, só título, veículo e data). Teste `live`: `uv run pytest -m live tests/test_scripting_live.py -s` (com `RECORD_LLM_FIXTURES=1`, regrava o fixture; o roteiro sai em `data/live/script.txt`). Duas rodadas reais sem 503, com JSON válido de primeira (números no `FEASIBILITY.md`).
  - **Decisões tomadas pelo agente dentro do plano (para o dono revisar no aceite):** (1) o roteiro cita **pautas** (`story_numbers`), não notícias; as fontes de cada seção são as notícias das pautas. (2) Categorias fixas em `Category` (ia, seguranca, mobile, negocios, infraestrutura, desenvolvimento, produtos, ciencia, cultura, outra). (3) Regra editorial de vida pessoal no prompt: "só quando afeta diretamente uma empresa, um produto ou o mercado; nada de fofoca". (4) Prompt pede 6 a 10 pautas, com 1 ou 2 técnicas e 1 ou 2 de cultura tech se houver material. (5) O LLM recebe a faixa-alvo de 1.800 a 2.100 palavras; a validação aceita de 1.500 a 2.250. (6) `run_scripting` faz a transição de estado (avança ou marca falha), e o pipeline da Fase 6 só faz o commit.
  - **Achados:** (a) o `gemini-3.5-flash` responde como `gemini-3.6-flash` (apelido), então o 3.6 não serve de reserva; o `LLM_FALLBACK_MODEL` ficou vazio. (b) **Janela dos feeds:** a maioria cobre só 0,2 a 2,4 dias (10 a 50 itens), e uma coleta semanal pega só os últimos 1 ou 2 dias. Virou a decisão pendente D9 (Fase 6).
- **Sessão de 2026-12-02 (Fase 3):** Fase 2 aceita (PR #2 mergeado pelo dono). Fase 3 implementada na branch `fase-3-pesquisa-de-noticias`, **com commits e push feitos pelo agente**, por autorização do dono válida só para esta sessão (não é regra nova). Entregue:
  - `config/feeds.toml` com os 18 feeds do ADR 0003; caminho em `NEWS_FEEDS_FILE`, resumo em `NEWS_SUMMARY_MAX_CHARS` (500), timeout em `NEWS_FETCH_TIMEOUT` (20 s). `load_feeds` falha alto em configuração inválida (arquivo vazio, sem `name`/`url`, nome repetido); a coleta, não.
  - `news/normalize.py`: URL canônica (esquema/host em minúsculas, sem porta padrão, sem fragmento, sem `utm_*`/`fbclid`/`gclid`/`ref`/`source`/..., query ordenada; o caminho e a barra final não mudam), HTML para texto (tira `script`/`style`, desfaz entidades), corte do resumo em palavra inteira com "…", data do `feedparser` para `datetime` UTC com fuso.
  - `news/dedup.py`: duplicata por URL canônica ou por título parecido (`difflib` **por palavras**, limiar 0,9; por letras juntava "Apple lança" com "Apple adia"). Fica o item mais antigo; saída em ordem cronológica. Limiar conservador de propósito: duplicata que escapa a curadoria agrupa, notícia descartada por engano se perde.
  - `news/rss.py`: `RssNewsSource(feeds, summary_max_chars, timeout, transport)` e `from_settings`. Baixa com `httpx` (User-Agent genérico, sem dado pessoal), interpreta com `feedparser`, usa `updated` quando não há `published` (Atom), resumo cai para `content:encoded` se não houver `description`. Qualquer erro num feed vira `WARNING` com `stage=research`, `feed` e `error_type`, e a coleta segue. Recusa `start`/`end` sem fuso.
  - Testes: fixtures escritos à mão em `tests/fixtures/feeds/` (RSS do WordPress, Atom do The Register, HTML quebrado), servidos por `httpx.MockTransport`; 89 testes passam, ruff limpo em `src`/`tests`. Teste `live` (`uv run pytest -m live tests/test_rss_live.py -s`): **425 itens de 18 veículos em 10 s**, nenhuma duplicata removida nessa semana real.
  - Licenças verificadas: feedparser 6.0.14 (BSD-2-Clause), feedparser-sgmllib 2.1.0 (PSF-2.0), httpx 0.28.1 (BSD-3-Clause). Nenhum serviço externo novo (o `FEASIBILITY.md` já cobre RSS).
  - Pontos para o dono avaliar no aceite: (1) `ruff check .` acusa linhas longas em `spikes/rss_probe.py` (antigo, não mexi); (2) `CollectedNews` não leva o idioma do feed (`lang` fica só no TOML); se a curadoria da Fase 4 precisar, é um campo novo no dataclass; (3) o padrão de "últimos 7 dias" (RF04) e a gravação em `NewsItem` ficam para o pipeline (Fase 6).
- **Sessão anterior de 2026-12-02 (Fase 2):** tarefa 3 commitada pelo dono (`b8e47f4`), CHECK mantida na 0002. Prova do `UNIQUE` de `period_key` em `tests/test_episode_period_key.py`. Tarefa 4 (interfaces e fakes, ADR 0005) feita; Fase 2 aceita e mergeada (PR #2).
- **Sessão de 2026-12-01:** tarefa 1 da Fase 2 aceita pelo dono ("siga com o plano"); tarefa 3 (máquina de estados) implementada, **aguardando validação** (nada commitado). Novo `src/techcast/episodes/state.py` com `start`, `advance`, `fail(episode, error)`, `retry` e a tabela `ALLOWED_TRANSITIONS`; transição inválida levanta `InvalidTransitionError` sem alterar o episódio. As funções não fazem commit (é papel do pipeline, Fase 6). `Episode.__init__` agora preenche `status=pending` em memória (o `default=` do `mapped_column` só vale no flush). CHECK nova `ck_episodes_failed_stage_iff_failed` (`failed_stage` preenchido se e só se `status = failed`) no modelo e **editada na migration 0002**, com aval do dono. Atenção: o dono aprovou isso achando que a 0002 não estava commitada, mas durante a sessão ela foi commitada (`30d5f3c`) e enviada a `origin/fase-2-modelo-de-dados`, ainda sem merge na `main`. Falta o dono confirmar se mantém a edição ou se a CHECK vai para uma migration 0003. `tests/test_episode_state.py`: caminho feliz, falha e reprocessamento em cada etapa, transições inválidas sem efeito colateral, ida e volta no banco e a CHECK barrando escrita direta. `uv run pytest` passa (36 testes); ruff limpo em `src`/`tests`; `alembic upgrade`/`downgrade base`/`check` limpos (o `alembic check` não compara CHECKs; conferido no `sqlite_master`).
  - **Decisões da tarefa 3 (do dono):** lógica num módulo `state.py` (e não métodos no modelo nem biblioteca externa); `retry` limpa `failed_stage` e `error_message` (o histórico fica nos logs); CHECK de coerência na própria 0002. Sem transição `pending → failed`: o pipeline grava a etapa antes de rodá-la, então toda falha ocorre numa etapa. `published` é terminal; reenvio de entrega é por `Delivery` (RF24). A CHECK não cobre `error_message` (o pedido foi só `failed_stage`).
  - **Decisões da tarefa 1 (do dono):** (1) a pauta se liga às notícias por `EpisodeNewsItem.story_id` (opcional, `SET NULL`), sem tabela nova: uma notícia fica em uma só pauta por episódio; (2) `status` e `failed_stage` são `Enum` guardado como `VARCHAR` + `CHECK`, com `EpisodeStatus` e `EpisodeStage` separados (`failed_stage` não aceita `pending`, `published` nem `failed`); (3) sem `is_admin` em `users` (o admin usa senha de variável de ambiente, Fase 8). Fora do combinado: `UserChannel` só tem `telegram` (um canal por usuário não faz sentido para o feed RSS, que é público); canal novo exige migration da `CHECK`.
  - **Convenções que ficaram no código:** `NAMING_CONVENTION` no `Base` (constraints com nome previsível, exigido pelo modo batch do SQLite); datas guardadas em UTC, mas o SQLite devolve `datetime` **sem fuso** na leitura (o código que comparar datas lidas do banco precisa tratar isso); `period_key` único e nulo nos manuais (vários `NULL` são permitidos). A prova do `UNIQUE` e das `CHECK`s é a tarefa 5.
  - **Sessão anterior (Fase 1):** Fase 1 aceita e fechada; ADRs 0002 (TTS), 0003 (feeds) e 0004 (LLM) aceitos. Pendências [H] no `FEASIBILITY.md`: cotas exatas do free tier do Gemini (Fase 4) e cadastro do feed no Spotify (Fase 9). Segunda tarefa da Fase 1 feita (roteiro de teste com o Gemini, D1). Criado `spikes/gemini_script.py`: coleta os 18 feeds da lista atual (7 dias, resumo cortado em 500 caracteres), faz a curadoria (chamada 1) e o roteiro (chamada 2) por `httpx` direto, valida o JSON com Pydantic e imprime os tokens. Rodar: `uv run --group spikes python -u spikes/gemini_script.py --model gemini-3.5-flash` (saídas em `spikes/out/`, ignorada pelo git). `GEMINI_API_KEY` entrou no `.env.example`; a chave real está no `.env` do dono.
  - **Segunda rodada, 18 feeds (419 itens: 245 pt, 174 en), gemini-3.5-flash:** curadoria 36.145 tokens de entrada, 570 de saída e 3.634 de raciocínio (22 s); roteiro 6.248 de entrada, 3.363 de saída e 10.012 de raciocínio (82 s). Total por episódio: ~42,4 mil de entrada e ~17,6 mil de saída (com raciocínio). 2.043 palavras, 8 seções, 77 fontes, JSON válido, **sem nenhum 503 nessa rodada**. As pautas escolhidas tiveram 42 itens em português e 35 em inglês (mistura equilibrada), mas nenhuma pauta saiu do InfoQ nem foi de desenvolvimento ou arquitetura: a curadoria ainda favorece notícia geral, e o ajuste de prompt para profundidade técnica fica para a Fase 4.
  - **Primeira rodada, 14 feeds (gemini-3.5-flash, 378 itens):** curadoria com 35.706 tokens de entrada, 388 de saída e 3.632 de raciocínio; roteiro com 3.220 de entrada, 3.458 de saída e 6.979 de raciocínio. Total por episódio: ~38,9 mil de entrada e ~14,5 mil de saída (com raciocínio). O roteiro saiu com 2.111 palavras (alvo 1.500 a 2.250), 8 seções, 29 fontes distintas, nenhum id inválido, JSON válido de primeira, tom e pt-BR bons, rumores marcados como rumor.
  - **Achado principal: confiabilidade, não qualidade.** O `gemini-2.5-flash` não está disponível para contas novas (404). Em 2026-11-11, `gemini-3.8-flash` e `gemini-3.7-flash` não responderam nem a um "olá" em 100 s; `gemini-3.6-flash` e `gemini-3.5-flash` devolveram 503 ("alta demanda") em várias chamadas, e um dos roteiros falhou nas 4 tentativas. Com nova tentativa (espera de 15 s por tentativa) as execuções terminaram, mas a curadoria levou 16 a 45 s e o roteiro 59 s. Nenhum 429 apareceu. Ainda não há um modelo estável escolhido.
- **Em andamento:** nada. Fase 4 completa, aguardando validação do dono.
- **Bloqueios:** nenhum. D3, D4, D5, D7 e D9 seguem pendentes (D9 é nova e precisa de decisão antes da Fase 6). Preferência do dono no canal (D3): gosta mais do Spotify, mas quer comparar com o Telegram antes de decidir.
- **Decisões de sessão:**
  - O dono autorizou o agente a criar branches (commits e push continuam com o dono, exceto quando ele liberar numa sessão específica, como na Fase 3).
  - Gemini no spike: `httpx` direto, duas chamadas, os feeds da lista atual (ver abaixo). O SDK `google-genai` fica para a Fase 4, com ADR próprio.
  - Feeds (D6), lista de 2026-11-12 (substitui o corte de 2026-11-09; falta o ADR): **18 feeds, 9 BR e 9 estrangeiros.** BR: Tecnoblog, Canaltech, Tecmundo, Olhar Digital, Adrenaline, Mobile Time, Convergência Digital, Meio Bit, Núcleo. Estrangeiros: The Verge, TechCrunch, Ars Technica, Engadget, MIT Technology Review, BleepingComputer, BBC Technology, The Register, InfoQ. Fora: Wired (cortado antes), Tom's Hardware, Google AI Blog, Hugging Face, OpenAI Blog, Cloudflare Blog, The Hacker News, Hacker News front page, Krebs, AWS News Blog, AnandTech. Reserva: NYT Technology, The Guardian, Showmetech, Folha Tec. O podcast deve ser técnico o bastante para quem trabalha na área, mas leve: pautas de cultura e entretenimento tech (GTA 6, caso Nvidia) são bem-vindas.
  - O dono dispensou o teste com os modelos lite (`gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`). Não repetir. A D1 segue aberta: só o `gemini-3.5-flash` foi avaliado de ponta a ponta; falta repetir em outro horário/dia para confirmar que os 503 foram pico passageiro. O roteiro do spike mencionou o lançamento do Gemini 4 Hydrogen, sucessor do 3.8 Flash (não verificado).
- **Observações para a Fase 4 (atendidas nos prompts e no provedor; ver a sessão de 2026-12-03/04):** (1) a mistura pt/en ficou equilibrada com 9 BR e 9 estrangeiros, mas falta profundidade técnica (nenhuma pauta de dev/arquitetura); pedir 1 a 2 pautas técnicas e 1 a 2 de cultura/entretenimento tech por episódio, para um público da área sem ficar massante. (2) Na primeira rodada ela agrupou notícias muito diferentes numa pauta (GTA 6 e PS5). (3) O dono considera pautas como GTA 6 e o caso Nvidia interessantes e bem-vindas; manter a marcação de rumor como rumor e definir só uma regra editorial para vida pessoal. (4) O pipeline precisa de nova tentativa com espera e, talvez, um segundo modelo de reserva, dada a taxa de 503.
- **Próximo passo:** o dono revisa a Fase 4 (código, as decisões listadas acima e um roteiro real em `data/live/script.txt`), commita na branch `fase-4-curadoria-e-roteiro` e abre o PR. Depois, Fase 5 (áudio, edge-tts com a voz Thalita, ADR 0002). Antes da Fase 6, decidir a D9 (coleta acumulada).

## Concluído

- [x] Especificação inicial e análise de viabilidade (`docs/FEASIBILITY.md`)
- [x] Documentos de base: `.claude/CLAUDE.md`, `docs/PROJECT.md`, `docs/TASKS.md`
- [x] D8. Banco de dados: SQLite com SQLAlchemy e Alembic ([ADR 0001](adr/0001-banco-de-dados.md))
- [x] D1. Provedor de LLM: Gemini Flash com modelo de reserva configurável ([ADR 0004](adr/0004-provedor-de-llm.md))
- [x] D2. Provedor de TTS: edge-tts (Thalita) com Piper de fallback ([ADR 0002](adr/0002-provedor-de-tts.md))
- [x] D6. Lista inicial de feeds: 18 feeds, 9 BR e 9 estrangeiros ([ADR 0003](adr/0003-lista-inicial-de-feeds.md))
- [x] Interfaces dos provedores: ABC, síncronas, LLM genérico, RSS fora do `Distributor` ([ADR 0005](adr/0005-interfaces-dos-provedores.md))
- [x] Cliente do Gemini: `httpx` direto, sem o SDK `google-genai` ([ADR 0006](adr/0006-cliente-http-do-gemini.md))

## Decisões pendentes

- [ ] D3. Canal do MVP: Spotify (feed RSS) ou Telegram. Sugestão: Telegram primeiro (sem depender do deploy), RSS para o Spotify em seguida. Necessária na Fase 7.
- [ ] D4. Quem pode pedir episódio manual (RF21): só o admin ou qualquer usuário. Sugestão: só o admin, para proteger cotas. Necessária na Fase 6.
- [ ] D5. Dia e hora do episódio semanal. Sugestão: segunda-feira, 6h, `America/Sao_Paulo`. Necessária na Fase 6.
- [ ] D9. Cobertura da semana: os feeds guardam só 0,2 a 2,4 dias de notícias (`FEASIBILITY.md`, medição da Fase 4). Sugestão: coletar todo dia (APScheduler) e acumular em `news_items`, e a etapa de pesquisa do episódio só vincula o que já está no banco. Isso leva a curadoria a ~2.000 a 2.800 itens por semana (~200 mil a 250 mil tokens [H]), então decidir junto um pré-filtro sem LLM ou uma curadoria em lotes. Necessária na Fase 6.
- [ ] D7. Cadastrar cartão no Google Cloud (TTS) e na Oracle (hospedagem). Sugestão: sim, com alerta de orçamento em US$ 1; se não, Piper/edge-tts e outra hospedagem. Necessária nas Fases 5 e 9.

## ✅ Fase 0: Fundação do projeto

- [x] Projeto `uv` com Python 3.12, `pyproject.toml` e pacote `src/techcast/`
- [x] `ruff` (lint e formatação) e `pytest` configurados, com um teste de exemplo
- [x] `config.py` com `pydantic-settings` e `.env.example`; `.gitignore` com `.env`, banco, áudios e `.claude/settings.local.json`
- [x] Logging estruturado no stdout
- [x] App FastAPI mínima com `GET /health`
- [x] SQLAlchemy + Alembic com SQLite e uma migration inicial vazia
- [x] Atualizar a seção "Comandos" do `CLAUDE.md` com os comandos testados

**Aceite:** `uv sync`, `uv run pytest`, `uv run ruff check .` e `uv run alembic upgrade head` passam numa cópia limpa do repositório; `GET /health` retorna 200.

## ✅ Fase 1: Testes de viabilidade (scripts descartáveis em `spikes/`)

- [x] Propor a lista inicial de feeds RSS e medir quantos itens por semana cada um gera (D6). Corte aprovado; resultado e ADR pendentes no último item da fase
- [x] Gerar um roteiro de teste com o Gemini a partir de notícias reais e medir tokens de entrada e saída (resultado em "Estado atual"; falta registrar no `FEASIBILITY.md`)
- [x] Confirmar no AI Studio os limites reais do free tier do modelo escolhido (aceito parcialmente: o painel só mostra uso, não cotas; sem 429 em nenhuma rodada e folga grande para 1 episódio/semana. Cotas exatas seguem [H] no `FEASIBILITY.md`)
- [x] Gerar o mesmo trecho de 1 minuto em Google Chirp 3 HD, edge-tts e Piper para audição (D2). Feito para edge-tts e Piper (`spikes/tts_voices.py`); o dono preferiu a **Thalita (edge-tts)**. Chirp 3 HD ficou de fora (depende do cartão, D7); o ADR de D2 propõe edge-tts como padrão e Piper como fallback
- [x] (Opcional) Rodar o mesmo roteiro com `claude -p` e medir o consumo. **Dispensado pelo dono** (o painel do AI Studio já deu uma ideia do consumo; Claude só manual, D1)
- [x] Levantar os requisitos atuais do Spotify for Creators para feed RSS (e-mail, capa, verificação). Resumo no `FEASIBILITY.md`, seção 4; capa quadrada até 3000 px, MP3, `itunes:email` público e nome de arquivo único por episódio
- [x] Registrar os resultados no `FEASIBILITY.md` e propor ADRs para D1, D2 e D6 (ADRs 0002, 0003 e 0004 escritos como "Proposto"; falta a aprovação do dono)

**Aceite:** cada [H] crítico do `FEASIBILITY.md` virou [C] ou foi corrigido; você ouviu as amostras de voz e aprovou os ADRs do LLM e do TTS.

## ✅ Fase 2: Modelo de dados e episódios

- [x] Modelos `User`, `Episode`, `NewsItem`, `Story`, `EpisodeNewsItem`, `Delivery`, com migration
- [x] `Episode.period_key` com `UNIQUE` para episódios agendados (RF22) (provado em `tests/test_episode_period_key.py`)
- [x] Máquina de estados do episódio com transições válidas e registro do erro e da etapa (RF19)
- [x] Interfaces `NewsSource`, `LLMProvider`, `TTSProvider`, `AudioStorage`, `Distributor`, com fakes para teste ([ADR 0005](adr/0005-interfaces-dos-provedores.md))
- [x] Testes das transições de estado e da restrição de unicidade (`tests/test_episode_state.py` e `tests/test_episode_period_key.py`)

**Aceite:** os testes provam que uma transição inválida é rejeitada e que um segundo episódio agendado na mesma semana falha no banco.

## ✅ Fase 3: Pesquisa de notícias

- [x] `RssNewsSource` com `httpx` + `feedparser`, lista de feeds configurável (RF08) (`news/rss.py`; lista em `config/feeds.toml`, caminho em `NEWS_FEEDS_FILE`)
- [x] Normalização: URL canônica, data em UTC, veículo, resumo sem HTML (RF05) (`news/normalize.py`; resumo cortado em `NEWS_SUMMARY_MAX_CHARS`, padrão 500)
- [x] Filtro pelo período e descarte de itens sem data (RF04, RF06)
- [x] Deduplicação por URL canônica e por similaridade de título (RF07) (`news/dedup.py`)
- [x] Tolerância a falhas: um feed fora do ar não derruba a coleta; fica registrado em log
- [x] Testes com feeds gravados em `tests/fixtures/` (mais um teste `live` com os feeds reais)

**Aceite:** com os fixtures, a coleta retorna só itens do período, sem URLs repetidas, e um feed inválido gera log de aviso sem exceção.

## 🔄 Fase 4: Curadoria e roteiro (completa, aguardando aceite)

- [x] Implementar o `LLMProvider` escolhido em D1, com chave por variável de ambiente (`content/gemini.py`, ADR 0006; `content/factory.py`)
- [x] Prompt de curadoria: agrupar duplicatas em pautas, escolher por relevância, categorizar (RF09) (`content/prompts.py`)
- [x] Prompt de roteiro: estrutura, transições, citação dos veículos, marcação de rumores, sem copiar trechos das matérias (RF10 a RF12)
- [x] Saída em JSON validada por Pydantic, com até 2 novas tentativas (`content/schemas.py`, `content/generation.py`)
- [x] Validação: tamanho entre ~1.500 e ~2.250 palavras e pelo menos uma fonte por pauta (RF13)
- [x] Persistir roteiro, pautas e o vínculo com as notícias (RF14) (`content/stage.py`)
- [x] Testes com respostas do LLM gravadas, incluindo uma resposta inválida (`tests/fixtures/llm/`, `test_scripting_recorded.py`)

**Aceite:** um roteiro gerado de verdade (teste `live`) tem as seções esperadas e cita fontes; nos testes, uma resposta inválida dispara nova tentativa e, depois do limite, marca o episódio como `failed` em `scripting`.

## ⬜ Fase 5: Geração de áudio

- [ ] Implementar o `TTSProvider` escolhido em D2 e o fallback, se aprovado
- [ ] Dividir o roteiro em partes dentro do limite do provedor, sem cortar frases (RF16)
- [ ] Juntar as partes com `ffmpeg` num MP3 mono de 64 a 96 kbps
- [ ] `LocalAudioStorage` com a pasta configurável (RF17)
- [ ] Testes da divisão do texto e da montagem com um TTS falso

**Aceite:** um roteiro de 2.000 palavras vira um MP3 único de 12 a 15 min e com menos de 10 MB, e o arquivo aparece no armazenamento ligado ao episódio.

## ⬜ Fase 6: Pipeline e agendamento

- [ ] Pipeline que executa as etapas em ordem e grava o status antes e depois de cada uma
- [ ] Reprocessamento a partir da etapa que falhou (RF20)
- [ ] Agendamento semanal com APScheduler no dia e hora de D5 (RF18)
- [ ] Execução manual pela linha de comando e por função reutilizável pela web (RF21)
- [ ] Proteção contra execução simultânea do mesmo episódio
- [ ] Testes de ponta a ponta com todos os provedores falsos, incluindo falha no meio

**Aceite:** com provedores falsos, um episódio vai de `pending` a `published`; uma falha forçada no TTS deixa `failed/synthesizing`, e o reprocessamento termina sem chamar de novo a pesquisa e o LLM.

## ⬜ Fase 7: Distribuição

- [ ] `TelegramDistributor` com `sendAudio`, título e lista de fontes na legenda (se D3 incluir Telegram)
- [ ] Vínculo do chat pelo link `t.me/<bot>?start=<token>` (RF03)
- [ ] `Delivery` por usuário, com status e reenvio do que falhou (RF24)
- [ ] Feed RSS de podcast em `/feed.xml` com capa, `itunes:owner` e enclosures (se D3 incluir Spotify) (RF26)
- [ ] Validação do feed num validador e cadastro no Spotify for Creators
- [ ] Testes da montagem das mensagens e do XML do feed

**Aceite:** o episódio chega no Telegram de pelo menos dois usuários de teste e/ou o feed passa no validador e o episódio aparece no Spotify.

## ⬜ Fase 8: Interface web

- [ ] Página pública de cadastro com Jinja2 + HTMX, com validação dos campos (RF01, RF02, RF27)
- [ ] Histórico de episódios com player de áudio (RF28)
- [ ] Login do admin com senha de variável de ambiente e cookie de sessão
- [ ] Admin: roteiro e fontes de cada episódio (RF29)
- [ ] Admin: status, erro, botão de reprocessar e de episódio manual (RF30)
- [ ] Testes das rotas, incluindo acesso negado ao admin sem login

**Aceite:** um usuário novo se cadastra e recebe o link do bot; sem login, `/admin` redireciona para a página de login; com login, o admin dispara um episódio manual e acompanha o status.

## ⬜ Fase 9: Deploy (extra)

- [ ] `Dockerfile` e `docker-compose.yml` com volumes para o banco e os áudios
- [ ] VM na hospedagem escolhida em D7, com reinício automático (`restart: unless-stopped`)
- [ ] HTTPS para a web e o feed (Caddy ou Cloudflare Tunnel)
- [ ] Backup diário do SQLite
- [ ] Deploy reproduzível documentado (script ou GitHub Actions)
- [ ] Alerta de orçamento nos provedores com cartão

**Aceite:** o servidor reinicia e volta sozinho; o episódio da semana seguinte é gerado e entregue sem nenhuma ação manual.
