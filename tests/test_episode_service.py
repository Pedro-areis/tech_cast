"""Criação de episódios e reprocessamento (`episodes/service.py`)."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from techcast.episodes.models import Episode, EpisodeStage, EpisodeStatus
from techcast.episodes.state import InvalidTransitionError
from tests.helpers import utc
from tests.lazy import lazy

service = lazy("techcast.episodes.service")
SP = "America/Sao_Paulo"
MONDAY = datetime(2026, 11, 16, 6, 0, tzinfo=ZoneInfo(SP))


def count(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(Episode))


def fresh(session_factory: sessionmaker, episode_id: int) -> Episode:
    """Relê o episódio numa sessão nova: prova que houve commit."""
    with session_factory() as other:
        return other.get(Episode, episode_id)


def test_scheduled_episode_is_created_and_committed(session_factory):
    with session_factory() as session:
        episode = service.create_scheduled_episode(session, MONDAY, SP)
        episode_id = episode.id

    loaded = fresh(session_factory, episode_id)
    assert loaded.period_key == "2026-W47"
    assert loaded.status is EpisodeStatus.PENDING
    assert utc(loaded.period_start) == datetime(2026, 11, 9, 9, tzinfo=UTC)
    assert utc(loaded.period_end) == datetime(2026, 11, 16, 9, tzinfo=UTC)


def test_second_scheduled_creation_in_same_week_returns_none(session_factory):
    with session_factory() as session:
        first = service.create_scheduled_episode(session, MONDAY, SP)
        second = service.create_scheduled_episode(session, MONDAY + timedelta(hours=3), SP)

        assert first is not None
        assert second is None
        assert count(session) == 1
        # A sessão continua utilizável depois do rollback do IntegrityError.
        assert service.create_manual_episode(session, MONDAY) is not None
        assert count(session) == 2


def test_scheduled_episode_next_week_is_a_new_one(session_factory):
    with session_factory() as session:
        service.create_scheduled_episode(session, MONDAY, SP)
        other = service.create_scheduled_episode(session, MONDAY + timedelta(days=7), SP)

        assert other is not None
        assert other.period_key == "2026-W48"


def test_manual_episode_has_no_period_key_and_default_7_days(session_factory):
    now = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
    with session_factory() as session:
        episode = service.create_manual_episode(session, now)
        episode_id = episode.id

    loaded = fresh(session_factory, episode_id)
    assert loaded.period_key is None
    assert loaded.status is EpisodeStatus.PENDING
    assert utc(loaded.period_end) == now
    assert utc(loaded.period_start) == now - timedelta(days=7)


def test_manual_episode_with_custom_days_and_many_allowed(session_factory):
    now = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
    with session_factory() as session:
        first = service.create_manual_episode(session, now, days=3)
        second = service.create_manual_episode(session, now, days=3)

        assert first.id != second.id
        assert utc(first.period_start) == now - timedelta(days=3)


def make_failed(session: Session) -> Episode:
    episode = Episode(
        period_start=datetime(2026, 11, 9, tzinfo=UTC),
        period_end=datetime(2026, 11, 16, tzinfo=UTC),
        status=EpisodeStatus.FAILED,
        failed_stage=EpisodeStage.SYNTHESIZING,
        error_message="boom",
    )
    session.add(episode)
    session.commit()
    return episode


def test_retry_goes_back_to_failed_stage_and_commits(session_factory):
    with session_factory() as session:
        episode_id = make_failed(session).id
        returned = service.retry_episode(session, episode_id)
        assert returned.status is EpisodeStatus.SYNTHESIZING

    loaded = fresh(session_factory, episode_id)
    assert loaded.status is EpisodeStatus.SYNTHESIZING
    assert loaded.failed_stage is None
    assert loaded.error_message is None


def test_retry_of_episode_not_failed_raises(session_factory):
    with session_factory() as session:
        episode = service.create_manual_episode(session, MONDAY)
        with pytest.raises(InvalidTransitionError):
            service.retry_episode(session, episode.id)


def test_retry_of_unknown_id_raises_not_found(session):
    with pytest.raises(service.EpisodeNotFoundError):
        service.retry_episode(session, 999)
