# Fase 8: revisão (interface web)

Revisor sem contato com a implementação. Base: spec 001 (seção "### Fase 8: interface web", critérios de aceite da Fase 8, decisões 47, 50 e 54), `.claude/CLAUDE.md`, `git diff HEAD` e arquivos novos da branch `fase-8-interface-web`.

## Veredito: reprovado

Dois bloqueantes, ambos de correção pequena. O resto (autenticação, 503 com segredo vazio, sessão assinada e com expiração, autoescape, ausência de dados pessoais nas páginas públicas e nos logs, pipeline fora de `async def`) está correto e testado.

## Execução

- `uv run pytest`: **451 passando, 0 falhando** (4 `live` desmarcados), 6,9 s.
- `uv run ruff check . && uv run ruff format --check .`: sem apontamentos, 152 arquivos formatados.
- Observação: o relatório do implementador cita 1 falha em `test_retry_runs_pipeline_in_background_and_redirects` (teste dependente da data). Na versão atual do `tests/test_web_admin.py`, `add_failed_researching` já usa `datetime.now()` e o teste passa.

## Bloqueantes

### B1. XSS por URL `javascript:` nos links de fonte (página pública e admin)
- `src/techcast/web/templates/episodes.html:14` e `src/techcast/web/templates/admin_detail.html:28`: `<a href="{{ s.url }}">`.
- O autoescape do Jinja2 escapa `<`, `>`, `"`, `&`, mas **não** valida o esquema da URL. A URL vem do `<link>` do item RSS: `RSSNewsSource` (`news/rss.py:159-173`) só exige que o link não seja vazio, e `canonical_url` (`news/normalize.py:32`) preserva qualquer esquema.
- Reproduzido: `feedparser.parse(...)` com `<link>javascript:alert(1)</link>` devolve `'javascript:alert(1)'`; `canonical_url('javascript:alert(1)')` devolve `'javascript:alert(1)'`; o ambiente de templates renderiza `<a href="javascript:alert(document.cookie)">`. O mesmo vale para `data:text/html,...`.
- Impacto: um feed comprometido ou malicioso cuja notícia entre numa pauta gera XSS armazenado em `/episodios` (público) e no detalhe do admin. No admin, o script roda na origem do site com o cookie de sessão sendo enviado (mesma origem), então pode disparar `POST /admin/episodios` e `retry` (SameSite não protege aqui). Exige clique, mas o link aparece como "fonte" legítima.
- Correção sugerida (qualquer uma, de preferência as duas): (a) na coleta, descartar item cujo link não comece com `http://` ou `https://` (conta como `incomplete`); (b) nos templates, só renderizar o `href` se a URL for http(s), por exemplo um filtro/global `safe_url` no `templating.py`. Teste: notícia com `url="javascript:alert(1)"` não gera `href="javascript:` em `/episodios` nem no detalhe do admin.

### B2. Clique duplo em "Gerar episódio manual" cria e roda dois episódios
- `src/techcast/web/routes/admin.py:159-171`: cada `POST /admin/episodios` chama `create_manual_episode` (sem `period_key`, sem `UNIQUE`) e agenda `run_episode`. Dois cliques = dois episódios com ids diferentes, travas diferentes, rodando em paralelo.
- Consequência: o dobro de chamadas ao LLM e ao TTS (cota gratuita) e **duas entregas no Telegram para todos os usuários**, dois itens no feed.
- O critério de aceite 3 ("o admin dispara um episódio manual e o reprocessamento ... clique duplo → 'já em execução'") cobre o manual na leitura natural; hoje só o retry tem proteção e só o retry é testado (`test_retry_double_click_says_already_running`).
- Correção sugerida: antes de criar, se já existe episódio manual (`period_key IS NULL`) com status em `RUNNING`, responder 409 com "Episódio já em execução" e o link do episódio. Opcionalmente `hx-disabled-elt`/`onsubmit` para desabilitar o botão (só ergonomia, não substitui a checagem). Teste: dois `POST /admin/episodios` seguidos com o primeiro ainda `pending` (ou com a trava segurada) → um episódio só, segunda resposta com "já em execução". Se o dono preferir permitir manuais paralelos, registrar como decisão na spec e ajustar o critério.

## Recomendados

1. **`/episodios` não confere se o MP3 existe** (`routes/public.py:228-243`). O feed omite o item sem arquivo (decisão 58); a página pública mostra um player quebrado. Pior: episódio antigo com `audio_path` em caminho completo (anterior à decisão 47) expõe o caminho absoluto da máquina no HTML (`/audio//home/...`). Usar o mesmo filtro do feed (`storage.size`/existência e key sem `/`).
2. **Sem limite de tentativas no login** (`routes/admin.py:43-55`). Com senha única e o site público na Fase 9, força bruta fica livre. Sugestão barata: atraso fixo (ex.: 1 s) na senha errada, ou contador em memória por IP; e validar tamanho mínimo de `ADMIN_PASSWORD` e `SESSION_SECRET` (ex.: 12 e 32 caracteres) no `Settings`, desligando o admin (503) ou falhando na subida se forem curtos.
3. **CSRF: `SameSite=lax` é suficiente para o cenário, com ressalvas.** Avaliação: o cookie tem `SameSite=Lax` explícito (sem a exceção "Lax-by-default" de 2 min do Chrome), nenhum GET altera estado, o login não aceita CSRF útil (o atacante não sabe a senha), e o `duckdns.org` está na Public Suffix List, então outros subdomínios DuckDNS são cross-site. Clickjacking também fica coberto (o cookie Lax não vai em iframe cross-site). Ressalvas: não cobre sites irmãos no mesmo domínio registrável e é anulado por qualquer XSS na própria origem (ver B1). Recomendo defesa em profundidade barata: checar `Origin`/`Referer` igual ao host nos POSTs do admin (uma dependência no `router`), sem nova biblioteca. Registrar a escolha como decisão na spec.
4. **Enumeração de e-mail no cadastro**: "E-mail já cadastrado" revela que o endereço existe. É o contrato da spec (sem dizer de quem), então não é bloqueante; registrar o risco aceito e, se o dono quiser reduzir, combinar com limite de taxa no `/signup`.
5. **Testes faltando**: `/admin/lista` sem login (não está em `ADMIN_GETS`), `GET /admin/login` e `POST /admin/logout` com admin desligado (503), cadastro com `TELEGRAM_BOT_USERNAME` vazio (503 sem criar usuário, comportamento novo não previsto na spec: registrar como decisão), e o teste de XSS de B1.
6. **`_is_locked` adquire a trava de verdade** (`routes/admin.py:103-109`). Durante esse instante, outra execução legítima do mesmo episódio (a tarefa de fundo do primeiro clique, ou o agendador) recebe `EpisodeBusyError` e desiste em silêncio (só log `info`). No fluxo do retry o efeito líquido é uma execução só, então é aceitável, mas vale um comentário no código ou checar o status (`RUNNING`) antes da trava.

## Opcionais

- Polling do HTMX com sessão expirada: `/admin/lista` responde 303, o HTMX segue o redirect e troca a lista pela página de login inteira (HTML aninhado). Responder `HX-Redirect: /admin/login` quando `HX-Request` estiver presente.
- Logout não revoga cookie copiado (sessão sem estado no servidor); a forma de invalidar tudo é trocar o `SESSION_SECRET`. Vale uma linha no README/DEPLOY.
- Cabeçalhos de segurança (`X-Frame-Options: DENY`, `Content-Security-Policy` simples, `Referrer-Policy`) ficam baratos na Fase 9 via Caddy.
- `home.html:5`: "Todo semana" → "Toda semana".
- Conferir o `sha256` do `htmx.min.js` vendorizado contra o publicado do 2.0.4 e anotar no README (`e209dda5...fb447` neste arquivo).

## Checagens que passaram

- **Admin desligado**: `require_admin_enabled` (503) no `login_router` e encadeado em `require_admin`; testado para lista, detalhe, retry, manual e login com senha ou segredo vazios. Segredo aleatório no middleware quando vazio não abre nada (o 503 vem antes).
- **Senha**: `secrets.compare_digest` em bytes (`web/auth.py:36-39`); senha errada → 401 sem sessão; `session.clear()` antes de marcar login (sem fixação).
- **Sessão**: cookie assinado com `itsdangerous`, `HttpOnly`, `SameSite=Lax`, `https_only` configurável; `max_age` checado no `unsign` (expiração absoluta: o Starlette só reassina quando a sessão muda); teste de expiração e de cookie forjado.
- **Sem login** → 303 para `/admin/login` via `Depends(require_admin)` no router inteiro; POSTs sem login não criam episódio.
- **Open redirect**: só destinos fixos (`/admin`, `/admin/login`, `/admin/episodios/{id}` com `id` inteiro). Nenhum parâmetro `next`.
- **XSS no conteúdo**: autoescape ligado (padrão do `Jinja2Templates`), nenhum `|safe`/`Markup`; título, seções do roteiro, pautas, erro e nome de usuário saem escapados (teste com `<script>` no título). Única brecha é o esquema da URL (B1).
- **Dados pessoais**: páginas públicas sem e-mail, chat ID ou nome (teste); log do cadastro só com `user_id`; admin mostra usuário por id e nome, sem e-mail/chat ID; `caplog` sem e-mail, chat ID e senha. `SecretStr` em senha e segredo.
- **Pipeline**: todas as rotas são `def`; tarefas de fundo são `def` em `BackgroundTasks` (thread do pool); retry via `retry_and_run_episode` (decisão 50); `EpisodeBusyError` → 409 "Episódio já em execução" no retry.
- **Cadastro**: nome 1 a 120, e-mail até 254, minúsculas, duplicado em qualquer caixa → 422 "E-mail já cadastrado" sem dizer de quem; `UNIQUE` cobre a corrida; `secrets.token_urlsafe(24)`.
- **Contrato da tabela de rotas** respeitado; `/admin/lista` é rota extra (fragmento do polling), protegida pelo mesmo router.
- **Variáveis** em `config.py`, `.env.example` e README; dependências (`jinja2`, `python-multipart`, `itsdangerous`) aprovadas em P4. Sem migration, conforme a spec.

## Critérios de aceite

| Critério | Situação |
|---|---|
| Cadastro com link do bot; e-mail repetido (caixa diferente) → erro; inválidos → 422 | atendido (testes de cadastro) |
| Sem login → `/admin/login`; senha errada não cria sessão; `ADMIN_PASSWORD` vazio → 503 | atendido |
| Admin dispara manual e retry com fakes em `BackgroundTasks` e vê o status mudar; clique duplo → "já em execução" | **parcial**: retry ok; clique duplo no manual cria dois episódios (B2) |
| `/episodios` só `published`, com `<audio>` e fontes | atendido (ver recomendado 1) |
| Páginas públicas e logs sem e-mail nem chat ID | atendido |

4 de 5 atendidos.

## Re-revisão (volta 2)

**Veredito: aprovado.** `uv run pytest`: 474 passando, 0 falhando (4 `live` desmarcados). `ruff check` e `ruff format --check` sem apontamentos (154 arquivos).

### Bloqueantes
- **B1 resolvido.** O link é filtrado na coleta (`news/rss.py`: esquema que não seja http(s) é descartado e conta como `incomplete`, com WARNING sem dado pessoal) e na saída (filtro `safe_url` em `web/templating.py:38-46`, aplicado aos dois `href`). Testei o `safe_url` com `JAVASCRIPT:`, espaço ou `\t` antes, `java\tscript:`, `java\nscript:`, `\x01javascript:`, `data:`, `vbscript:`, `//evil.com`, `javascript&colon;`, `None` e vazio: todos viram `#`. `HTTPS://` passa. `http:javascript:x` e `https:/\evil` passam, mas são URLs http(s) e não executam script. Como o `urlsplit` do Python 3.12 remove `\t\r\n` e os controles C0 do começo, o parser concorda com o do navegador. Testes: `test_safe_url_blocks_non_http`, `test_pages_never_render_unsafe_href` e `test_rss_drops_non_http_links`.
- **B2 resolvido, com uma corrida pequena.** `routes/admin.py:184-188` responde 409 se já há manual (`period_key IS NULL`) em `RUNNING`, e o `test_manual_episode_double_click_creates_only_one` cobre o caso. A checagem e a criação não são atômicas: duas requisições que entram juntas no pool de threads (intervalo de poucos ms entre o `select` e o `commit`) ainda criam dois episódios. Um clique duplo comum (100 a 300 ms) já encontra o primeiro gravado. Fica como recomendado, não bloqueia.

### Correções que trouxeram pontos novos (recomendados)
1. **Corrida do B2**: um `threading.Lock` de módulo em volta de "checar + `create_manual_episode`" fecha a janela, porque o servidor roda um processo só (Fase 9). Custo baixo.
2. **O limite de login permite travar o admin de propósito** (`web/auth.py:104-129`, `routes/admin.py:54-58`). O contador é global e o bloqueio vem antes da comparação da senha: quem fizer 5 tentativas erradas a cada 5 min mantém o dono sem acesso, mesmo com a senha certa. É um trade-off aceitável para um admin só e protege bem contra força bruta. Registrar como decisão na spec. Se incomodar, contar por IP (atrás do Caddy isso exige ler `X-Forwarded-For` com proxy confiável, Fase 9). Por ficar no `app.state`, o contador vale por processo e zera no reinício, o que basta com um processo uvicorn.
3. **O mínimo de `ADMIN_PASSWORD` (12) e `SESSION_SECRET` (32) derruba tudo na subida.** O validador do `Settings` faz o `app = create_app(get_settings())`, a CLI e o agendador falharem na importação se os valores forem curtos. Falhar logo é a escolha certa, mas o README e o `.env.example` não falam do mínimo. Documentar nos dois e registrar como decisão.
4. **CSRF por `Origin`/`Referer`** (`web/auth.py:91-101`): faltando os dois, a requisição passa. Avaliação: risco baixo. Os navegadores atuais sempre mandam `Origin` em POST de outra origem, e `Origin: null` (iframe sandbox, `data:`) dá 403 porque o `netloc` fica vazio. Uma requisição sem nenhum dos dois vem de cliente que não é navegador e não carrega o cookie da vítima, e o `SameSite=Lax` continua valendo. A comparação ignora o esquema (`http://host` contra `https://host`); é irrelevante com HTTPS obrigatório no Caddy. Atrás do proxy é preciso manter o `Host` original (padrão do Caddy); conferir na Fase 9, como o implementador anotou.

### Outros recomendados da volta 1
- Rec. 1 (`/episodios` sem MP3 e com key inválida): resolvido em `routes/public.py:59-86` com o `exists` validado do storage, que nunca mostra caminho.
- Rec. 5 (testes que faltavam): resolvido.
- Rec. 6: mantido como estava e com log WARNING, aceitável.
- Rec. 4 (enumeração de e-mail): continua como risco aceito pela spec. Registrar.

### Critérios de aceite
5 de 5 atendidos.
