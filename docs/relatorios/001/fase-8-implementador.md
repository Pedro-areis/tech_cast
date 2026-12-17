# Fase 8: implementação

## Arquivos
Novos: `users/service.py`, `web/auth.py`, `web/deps.py`, `web/templating.py`, `web/routes/{__init__,public,admin}.py`, `web/static/htmx.min.js`, `web/templates/*.html` (9). Alterados: `web/app.py` (factory `create_app`), `config.py`, `.env.example`, `README.md`, `docs/PROJECT.md`, `pyproject.toml`, `uv.lock`.

## Dependências (uv add)
- jinja2 3.1.6: BSD-3-Clause
- python-multipart 0.0.33: Apache-2.0
- itsdangerous 2.2.0: BSD-3-Clause
Todas gratuitas, sem serviço externo.

## Decisões
- **HTMX vendorizado** (`web/static/htmx.min.js`, 2.0.4, licença 0BSD): mais simples que CDN+SRI (sem hash a manter, sem dependência de rede de terceiros, funciona offline). Custo: 50 KB no repositório.
- **HTMX e 4xx**: por padrão ignora respostas 422; o `<meta name="htmx-config">` do `base.html` manda trocar o fragmento em qualquer status.
- **CSRF**: `SessionMiddleware` com `same_site="lax"`: o navegador não envia o cookie em POST iniciado por outro site, que é o ataque. Basta para este caso (um único admin, navegadores atuais, nenhum POST/ação em GET). Limites: não protege contra subdomínios irmãos nem navegadores muito antigos; se o deploy colocar outras apps no mesmo domínio registrável, rever (token CSRF ou checagem de `Origin`). Nenhuma dependência adicionada.
- **Admin desligado**: `require_admin_enabled` (503) vem antes do login; `require_admin` (303 para `/admin/login`) é dependência do router inteiro. Segredo vazio: o middleware recebe um segredo aleatório só para não quebrar a importação; o admin responde 503 de qualquer forma.
- **Clique duplo**: a rota consulta a trava (`episode_lock` adquirida e solta) e responde 409 com "Episódio já em execução". Se a corrida passar da checagem, o `EpisodeBusyError` no background é só logado. Reprocessar episódio não `failed` também dá 409.
- **Pipeline**: tarefas de fundo são funções `def` comuns (`BackgroundTasks` roda em thread); as rotas são `def`. Retry usa `retry_and_run_episode` (decisão 50).
- **E-mail**: regex simples, sem `email-validator` (evita dependência).
- **Cadastro sem bot configurado** (`TELEGRAM_BOT_USERNAME` vazio): 503 sem criar usuário.
- **Lifespan** continua lendo `get_settings()` do módulo (contrato de `tests/test_scheduler.py`); só o middleware usa as settings da factory.
- Log do cadastro só leva o `user_id`.
- RF02: marcado parcial no PROJECT.md (canal único e `is_paused` sem tela).

## Fora do escopo / observações
- Pesquisa não feita sobre `fase-8-testes.md`: nada alterado nos testes.
- Após o retry, a página de detalhe pode mostrar "Falhou" por instantes (a transição acontece no background); o admin recarrega. A lista faz polling.

## Testes
`uv run pytest`: 450 passam, 1 falha: `test_retry_runs_pipeline_in_background_and_redirects`. Causa (defeito do teste, dependente da data): o episódio de `add_failed_researching` usa o período fixo 2026-11-23 a 2026-11-30, mas `world` gera notícias a partir de `now - 6 dias` (hoje 2026-12-11, fora do período), então a pesquisa falha com "nenhuma notícia no período". Só passa se a data estiver entre ~29/11 e ~5/12/2026. Correção sugerida: o teste passar `start/end` ao `add_episode` a partir de `datetime.now()`, ou `build_world(first_day=START)` para esse teste. A rota retorna 303 e dispara o retry corretamente. Ruff check/format passam.

## Conceitos novos
- **Factory `create_app(settings)`**: função que monta e devolve a `FastAPI`. Usada porque o `SessionMiddleware` é fixado na construção e precisa do segredo; testes criam apps com settings próprias. `app = create_app(get_settings())` segue para o uvicorn. `web/app.py`.
- **Jinja2Templates**: renderiza HTML a partir de arquivos com `{{ variável }}`, `{% for %}`, `{% extends %}`; escapa HTML por padrão (protege de XSS). `web/templating.py`, `web/templates/`.
- **Form e python-multipart**: `Annotated[str, Form()]` lê campos de formulário `application/x-www-form-urlencoded`; precisa do pacote `python-multipart`. Campos opcionais (`= None`) deixam nossa validação devolver 422 em português. `routes/public.py`, `routes/admin.py`.
- **SessionMiddleware e itsdangerous**: guarda `request.session` (um dict) num cookie assinado (`itsdangerous`); sem o segredo, o cookie não é forjável. Opções: `max_age`, `same_site`, `https_only`. O conteúdo é visível ao cliente (só assinado), por isso só guardamos `admin=True`. `web/app.py`.
- **Depends com redirecionamento**: `require_admin` levanta `HTTPException(303, headers={"Location": ...})`; usada em `APIRouter(dependencies=[...])` vale para todas as rotas do grupo e roda antes do corpo. `web/auth.py`.
- **BackgroundTasks**: `background.add_task(fn, ...)` roda `fn` depois de enviar a resposta; funções `def` rodam em thread. Permite responder 303 na hora e rodar o pipeline longo sem `async def` (ADR 0005). `routes/admin.py`.
- **HTMX** (`hx-post`, `hx-target`, `hx-swap`, `hx-get`, `hx-trigger="every 5s"`): atributos HTML que fazem requisições e trocam pedaços da página com o fragmento devolvido. Cadastro: `hx-post="/signup"` troca `#signup-result`. Lista do admin: o fragmento traz `hx-trigger="every 5s"` só enquanto algum episódio roda; ao terminar, a versão nova não tem o gatilho e o polling para. `templates/home.html`, `_admin_list.html`.
- **StaticFiles**: serve a pasta `web/static` em `/static`. `web/app.py`.
- **`app.dependency_overrides`**: usado pelos testes para trocar `get_session`, `get_pipeline_deps` etc. `web/deps.py` existe para isso.

## Correções da revisão (volta 1)
- **B1 (XSS por esquema de URL)**: `news/rss.py` descarta item cujo link não é http(s) (WARNING com o nome do feed, conta em `incomplete`); na saída, filtro Jinja `safe_url` (`web/templating.py`) devolve `#` para qualquer outro esquema, usado nos `href` de `episodes.html` e `admin_detail.html`. O feed RSS do podcast só leva títulos e veículos na descrição, sem URLs.
- **B2**: `POST /admin/episodios` responde 409 "Já há um episódio em execução." se existe manual (`period_key` NULL) em `pending` ou em etapa.
- **Rec. 1**: `/episodios` omite o episódio se `storage.exists(key)` falha ou a key é inválida (nunca mostra caminho). **Atenção**: o teste existente `test_episodes_lists_only_published_with_audio_and_sources` não criava o MP3; fiz o ajuste mínimo (`audio_dir` em `make_settings` e criação do arquivo `techcast-2026-W41.mp3` nesse teste). Nenhuma asserção foi alterada.
- **Rec. 2**: `LoginLimiter` (`web/auth.py`, em `app.state`, por app/processo, global): 5 falhas em 5 min → 429 "Muitas tentativas". Sucesso zera. `Settings` exige `ADMIN_PASSWORD` >= 12 e `SESSION_SECRET` >= 32 quando preenchidos (vazio = admin desligado).
- **Rec. 3 (CSRF)**: cookie com `SameSite=Lax` explícito mais `check_same_origin`: em POST, `Origin` (ou `Referer` se faltar) com host diferente do `Host` → 403; sem ambos (não é navegador) passa. Dependência nos dois routers do admin. Atrás do Caddy o `Host` original é repassado por padrão; conferir na Fase 9.
- **Rec. 5**: testes para `/admin/lista` sem login, 503 em `GET /admin/login`, `POST /admin/logout` e `/admin/lista` com admin desligado, cadastro sem `TELEGRAM_BOT_USERNAME` (503, nada criado).
- **Rec. 6**: `_is_locked` mantido; `EpisodeBusyError` nas tarefas de fundo agora é WARNING com `episode_id`.
- Extra: "Toda semana" em `home.html`. Testes novos em `tests/test_web_admin_review.py`. Suíte: 473 passando; ruff ok.
