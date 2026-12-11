# Fase 9 (deploy): revisão

Revisor sem acesso à implementação. Docker não está instalado nesta máquina: revisão por leitura, mais o que dá para executar fora do Docker (pytest, ruff, build do wheel).

## Veredito: aprovado (com ressalvas; o build e a VM continuam sem validação)

Nenhum bloqueante encontrado na leitura. Os critérios de aceite da Fase 9 são todos de validação manual (Docker/VM/Spotify) e ficam pendentes para o dono.

## O que foi executado
- `uv run pytest`: 474 passando, 4 deselecionados (live), 0 falhando.
- `uv run ruff check . && uv run ruff format --check .`: ok (inclui `scripts/backup_db.py`).
- `uv build --wheel`: o wheel contém `techcast/web/templates/*` e `techcast/web/static/htmx.min.js`. Logo, com `uv sync --no-editable`, templates e estáticos entram no venv copiado para a imagem (`web/templating.py` e `web/app.py` usam `Path(__file__).parent`, não o cwd).
- `scripts/entrypoint.sh` está com bit de execução (`-rwxr-xr-x`), terminações LF, e `core.filemode=true`: o modo 755 vai para o git e o `COPY` preserva.

## Itens verificados e corretos
- **Arquivos na imagem:** `alembic.ini`, `migrations/`, `config/` e `scripts/` copiados no runtime (`Dockerfile:39-42`); `.dockerignore` não exclui nenhum deles. `alembic.ini` usa `script_location = %(here)s/migrations` e o `WORKDIR` é `/app`, então `alembic upgrade head` acha o ini e as migrations.
- **Caminhos relativos:** `NEWS_FEEDS_FILE=/app/config/feeds.toml` no Dockerfile; mesmo que o `.env` (copiado do `.env.example`) traga `./config/feeds.toml`, o cwd é `/app` e resolve para o mesmo arquivo. `DATABASE_URL`, `AUDIO_DIR`, `LOCKS_DIR` forçados no compose (`environment` vence `env_file`). `LocalAudioStorage` e as travas fazem `mkdir(parents=True)`.
- **Nomes de variáveis** do compose/Dockerfile batem com `src/techcast/config.py` (`DATABASE_URL`, `AUDIO_DIR`, `LOCKS_DIR`, `NEWS_FEEDS_FILE`, `SESSION_HTTPS_ONLY`).
- **PID 1 e sinais:** `exec uvicorn` no entrypoint (`scripts/entrypoint.sh:9`), sem `--workers` (decisão 46). `set -eu`: migration com erro derruba o container em vez de subir com schema velho.
- **Healthcheck** com `python -c urllib` (sem curl na slim), `/health` existe em `web/app.py:74`.
- **Caddy:** `reverse_proxy` preserva `Host` e envia `X-Forwarded-Proto/For`; o CSRF (`web/auth.py:54`) compara só o netloc do `Origin` com o `Host`, então funciona atrás do Caddy. `encode gzip` não comprime `audio/mpeg` (fora da lista padrão de tipos do Caddy), então o `Range` do `/audio/{key}` continua valendo.
- **Cookie `https_only`:** o `SessionMiddleware` marca `Secure` pela configuração, não pelo esquema da requisição; o navegador vê HTTPS e aceita. Não depende de `--proxy-headers` (ver R1 para o resto).
- **Segredos:** `.env` e `.env.*` fora do contexto de build; `chmod 600 .env` no passo a passo; token do DuckDNS só no crontab.
- **Backup:** `sqlite3.Connection.backup` (equivalente ao `.backup` do CLI), consistente com o banco em WAL em uso; `.tmp` + `integrity_check` + rename; rodízio de 7 por nome com timestamp ordenável; `DATABASE_URL` `sqlite:////app/data/techcast.db` vira `/app/data/techcast.db` corretamente; roda como usuário `app` via `docker compose exec`, então os arquivos ficam com o UID do dono de `./data`.
- **iptables da Oracle:** nas imagens Ubuntu da Oracle a regra 6 do INPUT é o REJECT, então `-I INPUT 6` está certo, e há a instrução de conferir. O `netfilter-persistent save` acontece antes de instalar o Docker (passo 3 antes do 4), o que evita salvar as regras dinâmicas do Docker. Observação: portas publicadas pelo Docker passam pelo FORWARD (DNAT), e o Docker insere as próprias regras acima do REJECT do FORWARD; as regras do INPUT são inofensivas e úteis se algum dia algo escutar direto no host.
- **Permissões:** `mkdir -p data` pelo usuário antes do primeiro `up` (senão o Docker cria a pasta como root) e UID/GID por build arg, com o sintoma descrito em "Problemas comuns".

## Bloqueantes
Nenhum.

## Recomendados
- **R1. `--proxy-headers --forwarded-allow-ips` no uvicorn** (`scripts/entrypoint.sh:9`). O uvicorn só confia em `X-Forwarded-*` vindos de `127.0.0.1` por padrão; o Caddy chega por outro IP da rede do compose, então dentro do app `request.url.scheme` é `http` e `request.client` é o IP do Caddy. Hoje não quebra nada (redirects do admin são relativos, templates usam caminhos relativos, feed usa `PUBLIC_BASE_URL`), mas o redirect automático de barra final do Starlette sai com `http://...` (um salto extra via Caddy, e perde o corpo em POST), e qualquer `url_for` futuro gera URL `http`. Como o app não publica porta, `--forwarded-allow-ips '*'` é seguro.
- **R2. Fixar a base do runtime** (`Dockerfile:24`): o builder é `bookworm` e o runtime `python:3.12-slim` hoje aponta para outra versão do Debian (trixie). Funciona (os wheels são manylinux e o venv aponta para `/usr/local/bin/python3`), mas mistura distros e muda sem aviso. Use `python:3.12-slim-bookworm`. Relacionado: `tzdata` (pacote Python) só entra no lock para Windows; o `ZoneInfo("America/Sao_Paulo")` validado em `Settings` depende do tzdata do sistema da imagem slim. Conferir no primeiro build (`docker run --rm techcast:latest python -c "import zoneinfo; zoneinfo.ZoneInfo('America/Sao_Paulo')"`), ou instalar `tzdata` explicitamente no apt para não depender disso.
- **R3. Rotação de log do Docker** (`docker-compose.yml`): o driver `json-file` padrão não tem limite; com o app 24/7 o log cresce sem fim no disco de 50 GB. Adicionar `logging: {driver: json-file, options: {max-size: "10m", max-file: "3"}}` nos dois serviços.
- **R4. Restauração com WAL** (`docs/DEPLOY.md:126-127`): a cópia de segurança `techcast.db.antes-restore` é feita só do `.db`; se o app tiver parado sem checkpoint (kill), o conteúdo recente está no `-wal` que é apagado na linha seguinte. Copiar também `-wal`/`-shm` para a cópia de segurança (ou rodar o `backup_db.py` antes de parar).
- **R5. Custo do IP reservado** (`docs/DEPLOY.md:18`): regra 6 do CLAUDE.md pede verificar e registrar no `FEASIBILITY.md` o custo e o limite de IP público reservado no Always Free antes de recomendar. Hoje não está registrado.
- **R6. Registrar na spec** a decisão "backup por script + cron do host (não APScheduler)" e "UID/GID por build arg com bind mount" (o próprio implementador sugere), e o DuckDNS como escolha final do DNS (ADR 0010 dizia "a confirmar na fase").

## Opcionais
- `scripts/backup_db.py:38-44`: se o `integrity_check` falhar, o `.tmp` fica para trás (não é apagado). Apagar no caminho de erro.
- `scripts/backup_db.py:52`: o padrão `sqlite:///./data/techcast.db` é relativo ao cwd; dentro do container o `DATABASE_URL` sempre existe, então só importa fora dele.
- `Dockerfile:31`: `groupadd --gid` falha se o GID do host já existir na imagem (ex.: 100). Improvável com 1000/1001.

## Critérios de aceite da Fase 9
| Critério | Situação |
|---|---|
| `docker compose up` local e build `linux/arm64` | Não verificável aqui (sem Docker). Arquivos coerentes; imagens-base multi-arch |
| Reinício volta sozinho; dados persistem | `restart: unless-stopped` e bind mount presentes; validação manual pendente |
| Backup diário gerado e restaurado | Script e cron prontos; teste manual de restauração pendente (dono) |
| `https://<domínio>/feed.xml` acessível e cadastrado no Spotify | Ação do dono |
| Episódio da semana seguinte gerado e entregue sem ação manual | Ação/observação do dono |

0 de 5 atendidos e verificados nesta revisão; todos dependem de Docker, da VM ou de ações do dono. Nenhum foi contrariado pelos arquivos.

## Fora de escopo
Nenhuma mudança fora do escopo; `git diff HEAD` só altera `.env.example`, `README.md` e `docs/FEASIBILITY.md`, todas ligadas ao deploy.
