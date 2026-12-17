"""`log_context` (`logging.py`): campos de contexto em todos os logs do bloco (pendência R4).

Lê o stdout (JSON), e não o `caplog`: `configure_logging` troca os handlers do logger raiz,
e o que importa é o que sai no stdout em produção.
"""

import json
import logging

import pytest

from techcast.logging import configure_logging
from tests.lazy import lazy

log = lazy("techcast.logging")


@pytest.fixture
def stdout_logs(capsys):
    root = logging.getLogger()
    saved = root.handlers[:], root.level
    configure_logging("DEBUG")

    def read() -> list[dict]:
        lines = capsys.readouterr().out.splitlines()
        return [json.loads(line) for line in lines if line.startswith("{")]

    yield read
    root.handlers[:], root.level = saved[0], saved[1]


def test_fields_are_added_inside_the_block_and_not_outside(stdout_logs):
    logger = logging.getLogger("techcast.audio.edge")

    logger.info("antes")
    with log.log_context(episode_id=7, stage="synthesizing"):
        logger.info("dentro")
    logger.info("depois")

    before, inside, after = stdout_logs()
    assert "episode_id" not in before and "stage" not in before
    assert (inside["episode_id"], inside["stage"]) == (7, "synthesizing")
    assert "episode_id" not in after


def test_nested_contexts_add_up_and_restore(stdout_logs):
    logger = logging.getLogger("x")

    with log.log_context(episode_id=1):
        with log.log_context(stage="scripting"):
            logger.info("interno")
        logger.info("externo")

    inner, outer = stdout_logs()
    assert (inner["episode_id"], inner["stage"]) == (1, "scripting")
    assert outer["episode_id"] == 1 and "stage" not in outer


def test_explicit_extra_wins_over_context(stdout_logs):
    with log.log_context(episode_id=1, stage="scripting"):
        logging.getLogger("x").info("msg", extra={"stage": "outra"})

    (record,) = stdout_logs()
    assert record["stage"] == "outra"
    assert record["episode_id"] == 1


def test_context_is_restored_after_exception(stdout_logs):
    with pytest.raises(RuntimeError):
        with log.log_context(episode_id=1):
            raise RuntimeError
    logging.getLogger("x").info("fora")

    (record,) = stdout_logs()
    assert "episode_id" not in record
