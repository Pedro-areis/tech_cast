"""Coleta diária (`news/collect.py`, ADR 0007)."""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from techcast.news.models import NewsItem
from techcast.news.sources import CollectedNews
from tests.fakes import FakeNewsSource
from tests.lazy import lazy

collect = lazy("techcast.news.collect")
NOW = datetime(2026, 11, 20, 23, 0, tzinfo=UTC)


def news(n: int, title: str | None = None) -> CollectedNews:
    return CollectedNews(
        title=title or f"Notícia {n}",
        url=f"https://example.com/{n}",
        source_name="Tecnoblog",
        published_at=NOW - timedelta(hours=n),
        summary=f"Resumo {n}",
    )


def total(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(NewsItem))


def test_collect_saves_items_and_reports_counts(session):
    source = FakeNewsSource([news(1), news(2), news(3)])

    result = collect.collect_news(session, source, NOW - timedelta(days=1), NOW)

    assert result == collect.CollectResult(fetched=3, new=3)
    assert total(session) == 3
    saved = session.scalars(select(NewsItem).where(NewsItem.url == "https://example.com/2")).one()
    assert (saved.title, saved.source_name, saved.summary) == ("Notícia 2", "Tecnoblog", "Resumo 2")


def test_collect_does_not_duplicate_or_overwrite_existing_url(session):
    source = FakeNewsSource([news(1)])
    collect.collect_news(session, source, NOW - timedelta(days=1), NOW)

    changed = FakeNewsSource([news(1, title="Título alterado"), news(2)])
    result = collect.collect_news(session, changed, NOW - timedelta(days=1), NOW)

    assert result == collect.CollectResult(fetched=2, new=1)
    assert total(session) == 2
    first = session.scalars(select(NewsItem).where(NewsItem.url == "https://example.com/1")).one()
    assert first.title == "Notícia 1"  # a primeira coleta vence


def test_collect_passes_the_interval_to_the_source(session):
    source = FakeNewsSource([])
    start, end = NOW - timedelta(days=2), NOW

    collect.collect_news(session, source, start, end)

    assert source.calls == [(start, end)]


def test_collect_flushes_but_does_not_commit(session):
    collect.collect_news(session, FakeNewsSource([news(1)]), NOW - timedelta(days=1), NOW)

    assert total(session) == 1  # visível na própria sessão (flush)
    session.rollback()
    assert total(session) == 0  # nada foi gravado em definitivo


def test_job_collects_the_last_7_days_and_commits(session_factory):
    source = FakeNewsSource([news(1), news(30 * 24)])  # o segundo é de ~30 dias atrás

    result = collect.run_collection_job(session_factory, source, NOW)

    assert source.calls == [(NOW - timedelta(days=7), NOW)]
    assert result.new == 1
    with session_factory() as other:
        assert total(other) == 1


def test_job_respects_custom_days(session_factory):
    source = FakeNewsSource([])

    collect.run_collection_job(session_factory, source, NOW, days=2)

    assert source.calls == [(NOW - timedelta(days=2), NOW)]


def test_job_logs_error_and_does_not_propagate_source_exception(session_factory, caplog):
    source = FakeNewsSource([], fail_with=RuntimeError("feed fora do ar"))

    with caplog.at_level(logging.INFO):
        collect.run_collection_job(session_factory, source, NOW)  # não levanta

    assert any(r.levelno == logging.ERROR for r in caplog.records)
