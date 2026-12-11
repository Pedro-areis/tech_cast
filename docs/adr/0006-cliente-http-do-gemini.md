# 0006. Cliente do Gemini: `httpx` direto, sem o SDK `google-genai`

- **Status:** Aceito
- **Data:** 2026-12-04

## Contexto

O ADR 0004 escolheu o Gemini Flash como LLM e deixou para a Fase 4 a escolha entre chamar a API REST com `httpx` (como no spike da Fase 1) e usar o SDK oficial `google-genai`. O ADR 0005 já define que as novas tentativas por erro de transporte (503, 429) ficam dentro de cada provedor.

O projeto usa um único endpoint (`models/{modelo}:generateContent`), com um JSON pequeno de entrada e de saída.

## Decisão

O `GeminiLLMProvider` (`src/techcast/content/gemini.py`) chama a API REST com `httpx`, que já é dependência do projeto:

- a chave vai no cabeçalho `x-goog-api-key`, nunca na URL, para não aparecer em mensagem de erro nem em log;
- as novas tentativas (429, 500, 502, 503, 504, timeout e erro de rede) são escritas no próprio provedor, com espera crescente e limite configurável; os outros erros (400, 401, 403, 404) falham na hora;
- nos testes, um `httpx.MockTransport` responde no lugar da API, como nos testes do RSS da Fase 3.

## Alternativas consideradas

### SDK `google-genai` (3.7.0, Apache-2.0)
- **Prós:** mantido pelo Google; acompanha mudanças da API; tem novas tentativas prontas.
- **Contras:** traz `google-auth`, `requests`, `httpx2`, `websockets`, `tenacity` e `aiohttp` para usar um endpoint; esconde a requisição e a política de novas tentativas; testar exige simular o cliente do SDK ou interceptar a rede dele.

## Consequências

- **Positivas:** nenhuma dependência nova; o código da chamada e das novas tentativas fica visível e testável; padrão de teste igual ao da Fase 3.
- **Negativas:** se o Google mudar o formato da API REST, o ajuste é nosso. O formato usado (`contents`, `generationConfig`, `usageMetadata`) é o mesmo do spike da Fase 1.
