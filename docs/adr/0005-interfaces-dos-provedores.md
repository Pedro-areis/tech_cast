# 0005. Interfaces dos provedores: ABC, síncronas, LLM genérico

- **Status:** Aceito
- **Data:** 2026-12-02

## Contexto

O `CLAUDE.md` exige que toda integração externa passe por uma interface (`NewsSource`, `LLMProvider`, `TTSProvider`, `AudioStorage`, `Distributor`). Trocar de provedor deve exigir só uma nova implementação e uma variável de ambiente, e os testes usam fakes no lugar das APIs reais. A Fase 2 define esses contratos antes das implementações (Fases 3 a 7). Quatro escolhas moldam todas elas.

## Decisão

1. **Classes base abstratas (`abc.ABC`).** Cada implementação herda da interface; se faltar um método, o Python recusa instanciar a classe.
2. **Contratos síncronos.** O edge-tts, que só tem API `async`, chama `asyncio.run()` dentro da própria implementação. O pipeline roda numa thread (APScheduler, `BackgroundTasks`), nunca dentro de uma rota `async`.
3. **`LLMProvider` genérico:** `complete(prompt, *, json_schema=None) -> LLMResponse` (texto, modelo, tokens). Prompts, validação Pydantic e novas tentativas por JSON inválido ficam em `content/`. Novas tentativas por erro de transporte (503, 429) ficam em cada provedor. O modelo de reserva (ADR 0004) é um `FallbackLLMProvider(primary, fallback)`, que cumpre o mesmo contrato.
4. **`Distributor` só para entregas por usuário ("push").** `deliver(episode, recipient)` entrega a um usuário, e cada entrega vira uma `Delivery` (RF24). O feed RSS do Spotify é uma rota web ("pull"), fora do `Distributor`.

Os dados trocados com os provedores são dataclasses imutáveis (`CollectedNews`, `LLMResponse`, `EpisodeToSend`, `Recipient`, `SourceRef`), e não modelos do SQLAlchemy: os provedores não dependem do banco nem de uma sessão aberta. Os fakes ficam em `tests/fakes/`.

## Alternativas consideradas

### `typing.Protocol` em vez de ABC
- **Prós:** não exige herança (conformidade "por formato"); mais leve.
- **Contras:** só um verificador de tipos (mypy, pyright) acusa um método faltando, e o projeto não usa nenhum. Sem ele, o erro só aparece quando o método é chamado.

### Contratos `async`
- **Prós:** combinam com o edge-tts e com rotas `async` do FastAPI.
- **Contras:** o pipeline é sequencial, com um episódio por semana, e não ganha nada com concorrência. A sessão do SQLAlchemy já usada é síncrona, e o `async` espalharia `await` por todo o código.

### `LLMProvider` com métodos de domínio (`curate()`, `write_script()`)
- **Prós:** cada provedor poderia ajustar o prompt para o seu modelo.
- **Contras:** cada provedor repetiria a validação e as novas tentativas por JSON inválido, e trocar de LLM exigiria reescrever a lógica de conteúdo.

### Feed RSS como um `Distributor`
- **Prós:** um único conceito para "publicar".
- **Contras:** o feed não tem destinatário; seria preciso fingir um usuário para gerar a `Delivery`.

## Consequências

- Uma implementação incompleta falha logo ao ser instanciada, inclusive nos testes.
- Chamar o pipeline de uma rota `async` travaria o servidor (e o `asyncio.run()` do edge-tts falharia): a execução manual (RF21) precisa ir para uma thread.
- Ajustes de prompt por modelo, se forem necessários, vão para `content/`, e não para o provedor.
- Um canal "pull" novo (outro agregador de podcast) é rota web, não `Distributor`.
