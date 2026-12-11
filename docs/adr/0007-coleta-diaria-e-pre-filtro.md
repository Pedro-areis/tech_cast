# 0007. Coleta diária acumulada e pré-filtro sem LLM

- **Status:** Aceito
- **Data:** 2026-12-10

## Contexto

A Fase 4 mediu que a maioria dos 18 feeds (ADR 0003) guarda só os últimos 10 a 50 itens, o que cobre de 0,2 a 2,4 dias. Uma coleta única por semana, no horário do episódio, pega na prática os últimos 1 a 2 dias, e o episódio não cobre a semana (RF04).

Acumular a semana resolve a cobertura, mas cria outro problema: ~400 itens novos por dia somam de 2.000 a 2.800 por semana. Mandar tudo para a curadoria daria ~200 a 250 mil tokens numa chamada ao Gemini, e o limite por minuto (TPM) do plano gratuito não está confirmado (`FEASIBILITY.md`). A curadoria medida na Fase 1, com 419 itens, usou ~36 mil tokens e passou sem erro.

## Decisão

1. **Coleta diária.** Um job do APScheduler roda todo dia às 23h (`America/Sao_Paulo`), coleta os últimos 7 dias de todos os feeds e grava em `news_items`. A URL canônica já é `UNIQUE`, então a mesma notícia coletada em dias diferentes vira uma linha só. A etapa de pesquisa do episódio faz uma última coleta e depois lê do banco as notícias do período.
2. **Pré-filtro sem LLM** (`news/prefilter.py`), antes de ligar as notícias ao episódio. Limite de `NEWS_MAX_ITEMS` (padrão 450, perto do volume medido na Fase 1):
   - a **cobertura** de uma notícia é o número de outros veículos com título parecido (Jaccard das palavras de 4 letras ou mais, a partir de 0,5). Um fato que vários veículos noticiaram tende a ser mais importante;
   - o limite é repartido entre os veículos em cotas iguais; a sobra de um veículo com poucos itens vai para os demais;
   - dentro de cada veículo, entra primeiro a maior cobertura, depois a mais recente.
3. A curadoria do LLM (Fase 4) não muda: recebe no máximo `NEWS_MAX_ITEMS` notícias numa chamada.

## Alternativas consideradas

### Coleta a cada 6 horas
- **Prós:** pega mais dos feeds mais rápidos (Olhar Digital e The Verge guardam de 0,2 a 0,3 dia).
- **Contras:** mais requisições e mais um ajuste sem ganho claro; a curadoria não depende desses dois feeds. O horário pode virar expressão cron depois, se fizer falta.

### Só a coleta semanal
- **Prós:** nada a mudar.
- **Contras:** o episódio cobre só 1 ou 2 dias, o que contradiz a proposta do produto.

### Curadoria em lotes (map-reduce com o LLM)
- **Prós:** o LLM vê todas as notícias, então a seleção tende a ser melhor.
- **Contras:** de 6 a 8 chamadas e ~250 mil tokens por semana, mais exposição ao 503 e ao TPM desconhecido; muda a Fase 4, já entregue e aceita.

### Resumo mais curto (só título e ~100 caracteres)
- **Prós:** uma chamada só, mudança pequena.
- **Contras:** ainda ~100 a 120 mil tokens, que podem passar do TPM; a curadoria perde contexto.

## Consequências

- A cobertura da semana depende de o servidor estar ligado todos os dias às 23h. Um dia perdido reduz a cobertura daquele dia, sem quebrar o episódio.
- O pré-filtro pode descartar uma notícia relevante de um veículo com muito volume. A cota e a cobertura reduzem o risco; `NEWS_MAX_ITEMS` pode subir se o TPM permitir.
- Notícias de títulos em idiomas diferentes não se reconhecem como o mesmo fato no pré-filtro (a curadoria do LLM ainda as agrupa).
- `news_items` cresce ~2.800 linhas por semana. A limpeza de notícias antigas fica fora do MVP.
- Sem migration: `url UNIQUE` e `collected_at` já existem.
