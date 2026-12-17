"""Etapa `researching` (`news/stage.py`), com banco em memória e fonte falsa."""

import logging
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from techcast.config import Settings
from techcast.episodes.models import Episode, EpisodeNewsItem, EpisodeStage, EpisodeStatus
from techcast.episodes.state import InvalidTransitionError
from techcast.news.models import NewsItem
from techcast.news.sources import CollectedNews
from tests.fakes import FakeNewsSource
from tests.lazy import lazy

stage = lazy("techcast.news.stage")
START = datetime(2026, 11, 9, 9, tzinfo=UTC)
END = datetime(2026, 11, 16, 9, tzinfo=UTC)


def collected(n: int, when: datetime, source: str = "Tecnoblog") -> CollectedNews:
    return CollectedNews(
        title=f"Notícia única número {n} {'abcdefghij'[n % 10] * 5}",
        url=f"https://example.com/{n}",
        source_name=source,
        published_at=when,
        summary="",
    )


def db_item(n: int, when: datetime, source: str = "Tecnoblog") -> NewsItem:
    c = collected(n, when, source)
    return NewsItem(
        title=c.title, url=c.url, source_name=c.source_name, published_at=when, summary=""
    )


def make_episode(session: Session, status: EpisodeStatus = EpisodeStatus.RESEARCHING) -> Episode:
    episode = Episode(period_key="2026-W47", period_start=START, period_end=END, status=status)
    session.add(episode)
    session.commit()
    return episode


def linked_urls(session: Session, episode: Episode) -> set[str]:
    session.commit()
    session.expire_all()
    links = session.scalars(
        select(EpisodeNewsItem).where(EpisodeNewsItem.episode_id == episode.id)
    ).all()
    assert all(link.story_id is None for link in links)
    return {link.news_item.url for link in links}


def test_links_only_news_published_in_the_period(session):
    episode = make_episode(session)
    session.add_all(
        [
            db_item(1, START + timedelta(days=1)),
            db_item(2, START - timedelta(hours=1)),  # antes do período
            db_item(3, END),  # o fim é exclusivo
            db_item(4, END - timedelta(minutes=1)),
        ]
    )
    session.commit()

    ok = stage.run_research(episode, FakeNewsSource([]))

    assert ok is True
    assert episode.status is EpisodeStatus.SCRIPTING
    assert linked_urls(session, episode) == {"https://example.com/1", "https://example.com/4"}


def test_fetches_the_episode_period_and_saves_new_items(session):
    episode = make_episode(session)
    source = FakeNewsSource([collected(1, START + timedelta(days=2))])

    ok = stage.run_research(episode, source)

    assert ok is True
    assert source.calls == [(START, END)]
    assert linked_urls(session, episode) == {"https://example.com/1"}
    assert session.scalars(select(NewsItem)).one().url == "https://example.com/1"


def test_respects_max_items(session):
    episode = make_episode(session)
    session.add_all([db_item(n, START + timedelta(hours=n)) for n in range(1, 9)])
    session.commit()

    ok = stage.run_research(episode, FakeNewsSource([]), stage.ResearchOptions(max_items=5))

    assert ok is True
    assert len(linked_urls(session, episode)) == 5


def test_source_failure_is_a_warning_and_stage_goes_on_with_the_database(session, caplog):
    episode = make_episode(session)
    session.add(db_item(1, START + timedelta(days=1)))
    session.commit()
    source = FakeNewsSource([], fail_with=RuntimeError("rede fora"))

    with caplog.at_level(logging.INFO):
        ok = stage.run_research(episode, source)

    assert ok is True
    assert episode.status is EpisodeStatus.SCRIPTING
    assert linked_urls(session, episode) == {"https://example.com/1"}
    assert any(r.levelno == logging.WARNING for r in caplog.records)


def test_zero_candidates_fails_the_stage_without_links(session):
    episode = make_episode(session)
    session.add(db_item(1, START - timedelta(days=3)))  # fora do período
    session.commit()

    ok = stage.run_research(episode, FakeNewsSource([]))

    assert ok is False
    assert episode.status is EpisodeStatus.FAILED
    assert episode.failed_stage is EpisodeStage.RESEARCHING
    assert "nenhuma notícia no período" in episode.error_message
    assert linked_urls(session, episode) == set()


def test_reprocessing_does_not_duplicate_links_and_replaces_old_ones(session):
    episode = make_episode(session)
    stale = db_item(99, START - timedelta(days=30))  # não é do período
    session.add_all([stale, db_item(1, START + timedelta(days=1))])
    session.commit()
    session.add(EpisodeNewsItem(episode_id=episode.id, news_item_id=stale.id))
    session.commit()

    assert stage.run_research(episode, FakeNewsSource([])) is True
    first = linked_urls(session, episode)
    episode.status = EpisodeStatus.RESEARCHING  # reprocessamento
    session.commit()
    assert stage.run_research(episode, FakeNewsSource([])) is True

    assert linked_urls(session, episode) == first == {"https://example.com/1"}


def test_logs_counters_at_info_level(session, caplog):
    episode = make_episode(session)
    session.add(db_item(1, START + timedelta(days=1)))
    session.commit()
    source = FakeNewsSource([collected(2, START + timedelta(days=2))])

    with caplog.at_level(logging.INFO):
        stage.run_research(episode, source)

    wanted = {"fetched", "new", "in_period", "selected"}
    records = [r for r in caplog.records if wanted <= set(vars(r))]
    assert records and records[0].levelno == logging.INFO
    assert (records[0].fetched, records[0].new) == (1, 1)
    assert (records[0].in_period, records[0].selected) == (2, 2)


@pytest.mark.parametrize(
    "status", [EpisodeStatus.PENDING, EpisodeStatus.SCRIPTING, EpisodeStatus.FAILED]
)
def test_wrong_status_raises_without_calling_the_source(session, status):
    episode = Episode(period_start=START, period_end=END, status=status)
    if status is EpisodeStatus.FAILED:
        episode.failed_stage = EpisodeStage.SCRIPTING
    session.add(episode)
    session.commit()
    source = FakeNewsSource([])

    with pytest.raises(InvalidTransitionError):
        stage.run_research(episode, source)

    assert source.calls == []


def test_stage_name():
    assert stage.STAGE == "researching"


def test_options_from_settings():
    settings = Settings(_env_file=None, news_max_items=123, news_coverage_threshold=0.7)

    options = stage.ResearchOptions.from_settings(settings)

    assert (options.max_items, options.coverage_threshold) == (123, 0.7)
    assert (stage.ResearchOptions().max_items, stage.ResearchOptions().coverage_threshold) == (
        450,
        0.5,
    )
