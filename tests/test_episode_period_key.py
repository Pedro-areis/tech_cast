"""Idempotência do episódio semanal (RF22): o `UNIQUE` de `period_key` no banco.

O agendador vai tentar criar o episódio da semana; se ele rodar duas vezes na mesma
semana, a segunda inserção tem de falhar no banco, e não depender de uma checagem no
código que poderia ter condição de corrida.
"""

from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from techcast.episodes.models import Episode

PERIOD_START = datetime(2026, 11, 9, tzinfo=UTC)
PERIOD_END = datetime(2026, 11, 16, tzinfo=UTC)


def make_episode(period_key: str | None) -> Episode:
    return Episode(period_key=period_key, period_start=PERIOD_START, period_end=PERIOD_END)


def test_second_scheduled_episode_in_same_week_fails(session: Session):
    session.add(make_episode("2026-W46"))
    session.commit()

    session.add(make_episode("2026-W46"))
    with pytest.raises(IntegrityError, match="UNIQUE constraint failed: episodes.period_key"):
        session.commit()
    session.rollback()

    # A falha não deixa rastro: continua existindo um único episódio da semana.
    count = session.scalar(select(func.count()).select_from(Episode))
    assert count == 1


def test_scheduled_episodes_in_different_weeks_coexist(session: Session):
    session.add_all([make_episode("2026-W46"), make_episode("2026-W47")])
    session.commit()

    assert session.scalar(select(func.count()).select_from(Episode)) == 2


def test_manual_episodes_without_period_key_do_not_conflict(session: Session):
    # Episódios manuais (RF21) têm `period_key` NULL; vários NULL não violam o UNIQUE,
    # nem entre si nem com o agendado da mesma semana.
    session.add_all([make_episode(None), make_episode(None), make_episode("2026-W46")])
    session.commit()

    assert session.scalar(select(func.count()).select_from(Episode)) == 3
