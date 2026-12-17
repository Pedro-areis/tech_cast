"""Logging estruturado (uma linha JSON por evento) no stdout.

Em container, o stdout é coletado pela plataforma; JSON permite filtrar por
campo. Campos extras (ex.: `episode_id`, `stage`) vão no argumento `extra`:

    logger.info("etapa concluída", extra={"episode_id": 7, "stage": "scripting"})
"""

import json
import logging
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any, TextIO

# Atributos que todo LogRecord já tem; o que sobrar é "extra" e vira campo do JSON.
_STANDARD_ATTRS = set(logging.makeLogRecord({}).__dict__) | {"message", "asctime"}


# Campos de contexto do momento (ex.: `episode_id`, `stage`). `ContextVar` é uma variável
# cujo valor vale só para o fluxo de execução atual (a thread ou a tarefa asyncio), então
# dois episódios rodando em threads diferentes não misturam os campos. O dicionário nunca
# é alterado, só substituído por um novo (o padrão é `None`, e não `{}`, para não
# compartilhar um objeto mutável entre todos os fluxos).
_log_fields: ContextVar[dict[str, Any] | None] = ContextVar("log_fields", default=None)


@contextmanager
def log_context(**fields: Any) -> Iterator[None]:
    """Acrescenta `fields` a todo log emitido dentro do bloco `with`, mesmo por código que
    não os conhece (ex.: o edge-tts). Blocos aninhados somam os campos, e ao sair o valor
    anterior é restaurado (`reset` com o token devolvido por `set`)."""
    token = _log_fields.set({**(_log_fields.get() or {}), **fields})
    try:
        yield
    finally:
        _log_fields.reset(token)


class ContextFilter(logging.Filter):
    """Copia os campos do `log_context` para o registro, sem sobrescrever o que o
    chamador já passou em `extra` (o explícito vence)."""

    def filter(self, record: logging.LogRecord) -> bool:
        for key, value in (_log_fields.get() or {}).items():
            if key not in record.__dict__:
                setattr(record, key, value)
        return True  # nunca descarta o registro: só o enriquece


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        payload.update({k: v for k, v in record.__dict__.items() if k not in _STANDARD_ATTRS})
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


class _StdoutHandler(logging.StreamHandler):
    """Escreve no `sys.stdout` do momento de cada log (e não o do momento da criação do
    handler), como o `logging.lastResort` faz com o stderr. Assim a saída segue qualquer
    troca posterior do `sys.stdout` (o `capsys` do pytest, por exemplo)."""

    def __init__(self) -> None:
        logging.Handler.__init__(self)

    @property
    def stream(self) -> TextIO:
        return sys.stdout


def configure_logging(level: str = "INFO", stream: TextIO | None = None) -> None:
    """`stream` padrão: o stdout. A CLI usa o stderr, para o stdout ficar só com o resultado."""
    handler = logging.StreamHandler(stream) if stream else _StdoutHandler()
    handler.setFormatter(JsonFormatter())
    # No handler (e não num logger), o filtro vale para o registro de qualquer logger,
    # inclusive os de bibliotecas, que chegam ao handler do logger raiz.
    handler.addFilter(ContextFilter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level.upper())
