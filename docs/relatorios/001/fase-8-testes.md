# Fase 8: testes (TDD)

Arquivo: `tests/test_web_admin.py` (44 testes). Rodar: `uv run pytest tests/test_web_admin.py`.

## Pontos de injeção (contrato para o implementador)
- `techcast.web.app.create_app(settings) -> FastAPI`: o `SessionMiddleware` é fixado na construção, então precisa receber as settings. `app = create_app(get_settings())` continua existindo e não pode quebrar a importação com `ADMIN_PASSWORD`/`SESSION_SECRET` vazios.
- `techcast.web.deps.get_pipeline_deps() -> PipelineDeps` e `techcast.web.deps.get_session_factory() -> sessionmaker`: dependências usadas pelas rotas que agendam o pipeline em `BackgroundTasks` (`retry_and_run_episode(session_factory, id, deps, locks_dir)` e `run_episode`).
- `get_session` e `get_settings` sobrescritos como na Fase 7; `locks_dir` vem de `settings.locks_dir`.
- Settings novas: `admin_password` e `session_secret` (SecretStr, padrão vazio), `session_max_age` (28800), `session_https_only` (False).
- `TestClient` roda as `BackgroundTasks` antes de devolver a resposta; o teste lê o estado final no banco.

## Cobertura
- Cadastro: formulário em `/`; fragmento (sem `<html`) com `t.me/<bot>?start=<link_token>`; token de 32 caracteres e único; e-mail em minúsculas; duplicado (3 variações de caixa) 422 com "e-mail já cadastrado" sem vazar o dono; nome vazio/branco/121, e-mail vazio/inválido/longo, campos ausentes (422, nada criado); nome com 120 aceito.
- `/episodios`: só `published`, com `<audio>`, `/audio/{key}`, URL e veículo; vazio ok; sem e-mail, chat ID nem nome de usuário.
- Acesso: GET e POST do admin sem login 303 para `/admin/login` (sem efeitos); login público; senha errada e campo ausente sem sessão; login 303 para `/admin`; cookie `session` HttpOnly sem a senha; cookie forjado; logout; expiração (`SESSION_MAX_AGE=1`, dorme 2,2 s); senha ou secret vazios: 503 em todas as rotas do admin e no login, com o público no ar; defaults de config.
- Admin: lista (erro, etapa, link), polling `every 5s` só com episódio em execução; detalhe (roteiro, pauta, fonte com URL/veículo/data, entrega com id, nome, erro; sem e-mail/chat ID; HTML escapado; 404); retry (303 para o detalhe, pipeline com fakes chega a `published`, erro some); clique duplo (trava segurada no teste): resposta final com "já em execução" e episódio segue `failed`; retry 404; episódio manual (303, sem `period_key`, `published`).
- Logs: `caplog` sem e-mail, chat ID nem senha, no cadastro e nas ações do admin.

## Situação atual
44 testes: 4 falham (config sem os campos novos) e 40 dão erro na fixture (`create_app`/`web.deps` ausentes). Coleta da suíte intacta; demais 407 testes passam.

## Ambiguidades e decisões locais
- Senha errada: aceito 200, 401 ou 422 (spec não define). Clique duplo: aceito 200 ou 409, texto "já em execução" no corpo após seguir redirecionamentos (o `EpisodeBusyError` só ocorre no background; a rota precisa checar a trava antes ou o redirecionamento carregar a mensagem).
- Status exibido: não fixei rótulos traduzidos; a lista é checada pelo valor da etapa (`synthesizing`) ou "síntese".
- Retry de episódio não `failed` e erro de `itsdangerous` ausente (dependência ainda não instalada: `jinja2` e `python-multipart` já estão): não testados.
- Fora do arquivo: não testei `users/service.py` diretamente (interface não definida na spec); tudo via HTTP.
