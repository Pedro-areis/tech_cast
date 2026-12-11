#!/bin/sh
# Entrypoint do container: aplica as migrations e sobe UM processo uvicorn.
# Sem --workers: o agendador (APScheduler) vive dentro do processo; com 2 workers haveria
# --forwarded-allow-ips '*' é seguro aqui: a porta 8000 não é publicada no host, só o Caddy
# (rede interna do compose) a alcança.
# 2 agendadores disparando o mesmo job (decisão 46 da spec). Logs vão para o stdout.
set -eu

alembic upgrade head
exec uvicorn techcast.web.app:app --host 0.0.0.0 --port 8000 --no-access-log \
  --proxy-headers --forwarded-allow-ips '*'
