"""Etapa `distributing` (`distribution/stage.py`) com distribuidores e storage falsos."""

import logging
from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from techcast.audio.storage import audio_key
from techcast.distribution.base import Distributor, EpisodeToSend, Recipient
from techcast.episodes.models import (
    Delivery,
    DeliveryStatus,
    Episode,
    EpisodeNewsItem,
    EpisodeStage,
    EpisodeStatus,
    Story,
)
from techcast.episodes.state import InvalidTransitionError
from techcast.news.models import NewsItem
from techcast.users.models import User
from tests.fakes import FakeDistributor, InMemoryAudioStorage
from tests.lazy import lazy
from tests.test_audio_stage import SCRIPT

stage = lazy("techcast.distribution.stage")
MP3 = b"MP3-FINAL"


class LeakyDistributor(FakeDistributor):
    """Falha com uma mensagem que contém o chat ID (o pipeline não pode gravá-lo)."""

    def deliver(self, episode: EpisodeToSend, recipient: Recipient) -> None:
        raise ConnectionError(f"erro ao enviar para o chat {recipient.address}")


def make_episode(session: Session, storage: InMemoryAudioStorage) -> Episode:
    episode = Episode(
        period_key="2026-W48",
        period_start=datetime(2026, 11, 23, tzinfo=UTC),
        period_end=datetime(2026, 11, 30, tzinfo=UTC),
        status=EpisodeStatus.DISTRIBUTING,
        script=SCRIPT,
    )
    episode.audio_path = audio_key(episode)
    story = Story(position=1, title="Pauta", category="mobile")
    episode.stories.append(story)
    used = NewsItem(
        title="Usada",
        url="https://example.com/usada",
        source_name="Tecnoblog",
        published_at=datetime(2026, 11, 24, tzinfo=UTC),
        summary="",
    )
    unused = NewsItem(
        title="Não usada",
        url="https://example.com/nao-usada",
        source_name="Canaltech",
        published_at=datetime(2026, 11, 25, tzinfo=UTC),
        summary="",
    )
    episode.news_links.append(EpisodeNewsItem(news_item=used, story=story))
    episode.news_links.append(EpisodeNewsItem(news_item=unused))  # sem pauta
    session.add(episode)
    session.commit()
    storage.files[episode.audio_path] = MP3
    return episode


def make_user(session: Session, n: int, **kwargs) -> User:
    defaults = {
        "name": f"Usuário {n}",
        "email": f"user{n}@example.com",
        "channel_address": f"900{n}",
    }
    user = User(**{**defaults, **kwargs})
    session.add(user)
    session.commit()
    return user


def deliveries(session: Session) -> dict[int, Delivery]:
    session.commit()
    session.expire_all()
    return {d.user_id: d for d in session.scalars(select(Delivery))}


@pytest.fixture
def storage() -> InMemoryAudioStorage:
    return InMemoryAudioStorage()


def test_delivers_to_active_users_and_publishes(session, storage):
    episode = make_episode(session, storage)
    u1, u2 = make_user(session, 1), make_user(session, 2)
    distributor = FakeDistributor()

    ok = stage.run_distribution(episode, [distributor], storage)

    assert ok is True
    assert episode.status is EpisodeStatus.PUBLISHED
    assert sorted(r.user_id for _, r in distributor.sent) == [u1.id, u2.id]
    saved = deliveries(session)
    assert {d.status for d in saved.values()} == {DeliveryStatus.SENT}
    assert all(d.attempted_at is not None for d in saved.values())


def test_episode_to_send_carries_title_audio_and_only_story_sources(session, storage):
    episode = make_episode(session, storage)
    make_user(session, 1)
    distributor = FakeDistributor()

    stage.run_distribution(episode, [distributor], storage)

    (sent,) = distributor.episodes
    assert sent.episode_id == episode.id
    assert sent.title == SCRIPT["title"]
    assert sent.audio == MP3
    assert sent.audio_filename == episode.audio_path
    assert [(s.title, s.url, s.source_name) for s in sent.sources] == [
        ("Usada", "https://example.com/usada", "Tecnoblog")
    ]
    assert distributor.sent[0][1].address == "9001"


def test_paused_users_and_users_without_chat_receive_nothing(session, storage):
    episode = make_episode(session, storage)
    active = make_user(session, 1)
    make_user(session, 2, is_paused=True)
    make_user(session, 3, channel_address=None)
    distributor = FakeDistributor()

    ok = stage.run_distribution(episode, [distributor], storage)

    assert ok is True
    assert [r.user_id for _, r in distributor.sent] == [active.id]
    assert set(deliveries(session)) == {active.id}


def test_one_failure_does_not_block_the_others_and_episode_is_published(session, storage):
    episode = make_episode(session, storage)
    u1, u2 = make_user(session, 1), make_user(session, 2)
    distributor = FakeDistributor(fail_for={u1.id})

    ok = stage.run_distribution(episode, [distributor], storage)

    assert ok is True
    assert episode.status is EpisodeStatus.PUBLISHED
    saved = deliveries(session)
    assert saved[u1.id].status is DeliveryStatus.FAILED
    assert saved[u1.id].error_message
    assert saved[u1.id].attempted_at is not None
    assert saved[u2.id].status is DeliveryStatus.SENT


def test_error_message_and_logs_do_not_contain_the_chat_id(session, storage, caplog):
    episode = make_episode(session, storage)
    user = make_user(session, 1, channel_address="123456789")

    with caplog.at_level(logging.DEBUG):
        stage.run_distribution(episode, [LeakyDistributor()], storage)

    delivery = deliveries(session)[user.id]
    assert delivery.status is DeliveryStatus.FAILED
    assert "123456789" not in delivery.error_message
    assert "123456789" not in caplog.text
    assert "user1@example.com" not in caplog.text


def test_resend_only_to_deliveries_not_sent(session, storage):
    episode = make_episode(session, storage)
    u1, u2 = make_user(session, 1), make_user(session, 2)
    stage.run_distribution(episode, [FakeDistributor(fail_for={u1.id})], storage)
    first = deliveries(session)
    sent_at = first[u2.id].attempted_at
    episode.status = EpisodeStatus.DISTRIBUTING  # reprocessamento da etapa
    session.commit()
    second_distributor = FakeDistributor()

    ok = stage.run_distribution(episode, [second_distributor], storage)

    assert ok is True
    assert [r.user_id for _, r in second_distributor.sent] == [u1.id]
    after = deliveries(session)
    assert len(after) == 2  # reaproveita a Delivery existente
    assert after[u1.id].id == first[u1.id].id
    assert {d.status for d in after.values()} == {DeliveryStatus.SENT}
    assert after[u2.id].attempted_at == sent_at


def test_zero_recipients_publishes_and_logs_info(session, storage, caplog):
    episode = make_episode(session, storage)
    make_user(session, 1, is_paused=True)

    with caplog.at_level(logging.INFO):
        ok = stage.run_distribution(episode, [FakeDistributor()], storage)

    assert ok is True
    assert episode.status is EpisodeStatus.PUBLISHED
    assert deliveries(session) == {}
    assert any(r.levelno == logging.INFO for r in caplog.records)


def test_user_with_channel_without_distributor_is_ignored_with_warning(session, storage, caplog):
    episode = make_episode(session, storage)
    make_user(session, 1)

    with caplog.at_level(logging.INFO):
        ok = stage.run_distribution(episode, [], storage)

    assert ok is True
    assert episode.status is EpisodeStatus.PUBLISHED
    assert deliveries(session) == {}
    assert any(r.levelno == logging.WARNING for r in caplog.records)
    assert "user1@example.com" not in caplog.text


def test_missing_audio_fails_the_stage(session, storage):
    episode = make_episode(session, storage)
    make_user(session, 1)
    storage.files.clear()
    distributor = FakeDistributor()

    ok = stage.run_distribution(episode, [distributor], storage)

    assert ok is False
    assert episode.status is EpisodeStatus.FAILED
    assert episode.failed_stage is EpisodeStage.DISTRIBUTING
    assert episode.error_message
    assert distributor.sent == []


def test_wrong_status_raises(session, storage):
    episode = make_episode(session, storage)
    episode.status = EpisodeStatus.SYNTHESIZING
    session.commit()

    with pytest.raises(InvalidTransitionError):
        stage.run_distribution(episode, [FakeDistributor()], storage)


def test_stage_name_and_interface():
    assert stage.STAGE == "distributing"
    assert issubclass(FakeDistributor, Distributor)
