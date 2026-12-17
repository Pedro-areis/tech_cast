"""Correções da revisão da Fase 6: recuperação do disparo perdido, ordem das dependências,
coleta sem LLM, `episode resume`, retry dentro da trava, coleta sem corrida e validações."""

import importlib
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select

from techcast.config import Settings
from techcast.episodes.models import Episode, EpisodeStage, EpisodeStatus
from techcast.news.collect import collect_news
from techcast.news.models import NewsItem
from techcast.news.sources import CollectedNews
from techcast.scheduler import jobs
from tests.fakes import FakeNewsSource
from tests.pipeline_world import add_episode, build_world, load_episode, patch_assembler
from tests.test_cli import run_cli

SP = ZoneInfo("America/Sao_Paulo")
MONDAY_6AM = datetime(2026, 12, 14, 6, 0, tzinfo=SP)


def settings_for(tmp_path, **kw) -> Settings:
    return Settings(_env_file=None, locks_dir=str(tmp_path / "locks"), **kw)


def build(tmp_path, session_factory, now, deps=None, **kw):
    return jobs.build_scheduler(
        settings_for(tmp_path), session_factory, lambda: deps, now=lambda: now, **kw
    )


# 1. Recuperação do disparo perdido na subida


@pytest.mark.parametrize("late", [timedelta(minutes=30), timedelta(minutes=59), timedelta(0)])
def test_catch_up_is_scheduled_when_the_missed_fire_is_within_one_hour(
    tmp_path, session_factory, late
):
    scheduler = build(tmp_path, session_factory, MONDAY_6AM + late)

    assert scheduler.get_job(jobs.CATCH_UP_JOB_ID) is not None


@pytest.mark.parametrize(
    "late", [timedelta(minutes=61), timedelta(hours=2), timedelta(days=3), -timedelta(minutes=1)]
)
def test_catch_up_is_not_scheduled_after_the_grace_or_before_the_time(
    tmp_path, session_factory, late
):
    scheduler = build(tmp_path, session_factory, MONDAY_6AM + late)

    assert scheduler.get_job(jobs.CATCH_UP_JOB_ID) is None
    assert scheduler.get_job(jobs.WEEKLY_JOB_ID) is not None


def test_catch_up_runs_the_weekly_job_once_thanks_to_the_unique_period_key(
    tmp_path, session_factory, monkeypatch
):
    patch_assembler(monkeypatch)
    world = build_world(tmp_path, first_day=datetime.now(UTC) - timedelta(days=6))
    scheduler = build(tmp_path, session_factory, MONDAY_6AM + timedelta(minutes=20), world.deps)
    job = scheduler.get_job(jobs.CATCH_UP_JOB_ID)

    job.func(*job.args, **job.kwargs)
    job.func(*job.args, **job.kwargs)

    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Episode)) == 1


# 2. Dependências antes do episódio


def test_weekly_job_with_broken_deps_leaves_no_orphan_pending_episode(tmp_path, session_factory):
    def broken():
        raise RuntimeError("sem chave do Gemini")

    scheduler = jobs.build_scheduler(settings_for(tmp_path), session_factory, broken)
    job = scheduler.get_job(jobs.WEEKLY_JOB_ID)

    job.func(*job.args, **job.kwargs)

    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Episode)) == 0


# 3. Coleta sem LLM


def test_daily_collection_uses_only_the_source_factory(tmp_path, session_factory):
    source = FakeNewsSource([])

    def no_deps():
        raise AssertionError("a coleta não pode montar o LLM")

    scheduler = jobs.build_scheduler(
        settings_for(tmp_path), session_factory, no_deps, source_factory=lambda: source
    )
    job = scheduler.get_job(jobs.DAILY_JOB_ID)

    job.func(*job.args, **job.kwargs)

    assert len(source.calls) == 1


# 4 e 5. CLI: resume e retry na trava


@pytest.fixture
def cli(monkeypatch, session_factory, tmp_path):
    module = importlib.import_module("techcast.cli")
    settings = Settings(_env_file=None, locks_dir=str(tmp_path / "locks"))
    monkeypatch.setattr(module, "get_settings", lambda: settings)
    monkeypatch.setattr(module, "SessionLocal", session_factory)
    patch_assembler(monkeypatch)
    return module


def test_resume_runs_an_episode_stuck_in_a_stage_status(cli, capsys, session_factory, tmp_path):
    world = build_world(tmp_path, first_day=datetime(2026, 11, 23, tzinfo=UTC))
    cli.build_pipeline_deps = lambda _s: world.deps
    episode_id = add_episode(session_factory, EpisodeStatus.RESEARCHING)

    code, out = run_cli(cli, capsys, "episode", "resume", str(episode_id))

    assert code == 0 and "published" in out
    assert load_episode(session_factory, episode_id).status is EpisodeStatus.PUBLISHED


def test_resume_of_failed_episode_exits_1_and_unknown_exits_2(
    cli, capsys, session_factory, tmp_path
):
    cli.build_pipeline_deps = lambda _s: build_world(tmp_path).deps
    failed = add_episode(
        session_factory,
        EpisodeStatus.FAILED,
        failed_stage=EpisodeStage.SCRIPTING,
        error_message="x",
    )

    assert run_cli(cli, capsys, "episode", "resume", str(failed))[0] == 1
    assert run_cli(cli, capsys, "episode", "resume", "999")[0] == 2


def test_retry_is_inside_the_lock_busy_episode_stays_failed(cli, capsys, session_factory, tmp_path):
    from techcast.episodes.locks import episode_lock

    cli.build_pipeline_deps = lambda _s: build_world(tmp_path).deps
    episode_id = add_episode(
        session_factory,
        EpisodeStatus.FAILED,
        failed_stage=EpisodeStage.SYNTHESIZING,
        error_message="x",
    )

    with episode_lock(tmp_path / "locks", episode_id):
        code, _ = run_cli(cli, capsys, "episode", "retry", str(episode_id))

    assert code == 2  # "ocupado", não InvalidTransitionError
    assert load_episode(session_factory, episode_id).status is EpisodeStatus.FAILED


def test_days_must_be_positive(cli, capsys):
    code, _ = run_cli(cli, capsys, "episode", "run", "--manual", "--days", "0")

    assert code == 2  # erro de argumento do argparse


# 6. Coleta sem corrida


def test_collect_survives_a_url_written_by_another_session(session_factory):
    news = CollectedNews(
        title="Nova",
        url="https://example.com/race",
        source_name="X",
        published_at=datetime(2026, 11, 20, tzinfo=UTC),
        summary="",
    )
    start, end = datetime(2026, 11, 19, tzinfo=UTC), datetime(2026, 11, 21, tzinfo=UTC)

    class RacingSource(FakeNewsSource):
        def fetch(self, start, end):
            items = super().fetch(start, end)
            with session_factory() as other:  # outra sessão grava a URL no meio da coleta
                other.add(
                    NewsItem(
                        title="Outra",
                        url=news.url,
                        source_name="X",
                        published_at=news.published_at,
                        summary="",
                    )
                )
                other.commit()
            return [*items, news]

    with session_factory() as session:
        result = collect_news(session, RacingSource([]), start, end)
        session.commit()

        assert (result.fetched, result.new) == (1, 0)
        assert session.scalar(select(func.count()).select_from(NewsItem)) == 1


# Validações do Settings


def test_settings_reject_invalid_timezone_and_day_of_week():
    with pytest.raises(ValueError):
        Settings(_env_file=None, schedule_timezone="Marte/Olympus")
    with pytest.raises(ValueError):
        Settings(_env_file=None, schedule_day_of_week="segunda")
    assert Settings(_env_file=None, schedule_day_of_week="mon-fri").schedule_day_of_week
