"""Agendador (`scheduler/jobs.py`) e lifespan (`web/app.py`).

Nenhum teste espera o horário: conferem os triggers e calculam o próximo disparo.
O módulo `techcast.scheduler` e o `apscheduler` ainda não existem; o import fica dentro
dos testes (`lazy`), então cada teste falha sozinho, sem derrubar a coleta do pytest.
"""

import logging
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from techcast.config import Settings
from techcast.episodes.models import Episode, EpisodeStatus
from tests.fakes import FakeNewsSource
from tests.lazy import lazy
from tests.pipeline_world import build_world, patch_assembler

jobs = lazy("techcast.scheduler.jobs")
SP = ZoneInfo("America/Sao_Paulo")
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)  # quinta-feira, 09h em São Paulo


def make_settings(tmp_path, **overrides) -> Settings:
    return Settings(_env_file=None, locks_dir=str(tmp_path / "locks"), **overrides)


def build(settings, session_factory, deps=None):
    return jobs.build_scheduler(settings, session_factory, lambda: deps)


def fields(job) -> dict[str, str]:
    return {f.name: str(f) for f in job.trigger.fields}


def test_weekly_job_is_monday_6am_in_sao_paulo(tmp_path, session_factory):
    scheduler = build(make_settings(tmp_path), session_factory)

    job = scheduler.get_job("weekly_episode")

    assert job is not None
    assert (fields(job)["day_of_week"], fields(job)["hour"], fields(job)["minute"]) == (
        "mon",
        "6",
        "0",
    )
    assert str(job.trigger.timezone) == "America/Sao_Paulo"
    assert job.trigger.get_next_fire_time(None, NOW) == datetime(2026, 12, 14, 6, 0, tzinfo=SP)


def test_weekly_job_misfire_coalesce_and_single_instance(tmp_path, session_factory):
    job = build(make_settings(tmp_path), session_factory).get_job("weekly_episode")

    assert job.misfire_grace_time == 3600
    assert job.coalesce is True
    assert job.max_instances == 1


def test_daily_collection_job_runs_at_23h(tmp_path, session_factory):
    job = build(make_settings(tmp_path), session_factory).get_job("daily_collect")

    assert (fields(job)["hour"], fields(job)["minute"]) == ("23", "0")
    assert fields(job)["day_of_week"] == "*"
    assert str(job.trigger.timezone) == "America/Sao_Paulo"
    assert job.trigger.get_next_fire_time(None, NOW) == datetime(2026, 12, 10, 23, 0, tzinfo=SP)
    assert job.max_instances == 1


def test_schedule_follows_the_settings(tmp_path, session_factory):
    settings = make_settings(
        tmp_path,
        schedule_day_of_week="fri",
        schedule_hour=8,
        schedule_minute=30,
        news_collect_hour=22,
    )
    scheduler = build(settings, session_factory)

    weekly, daily = scheduler.get_job("weekly_episode"), scheduler.get_job("daily_collect")

    assert (fields(weekly)["day_of_week"], fields(weekly)["hour"], fields(weekly)["minute"]) == (
        "fri",
        "8",
        "30",
    )
    assert fields(daily)["hour"] == "22"


def test_daily_job_is_not_registered_when_collection_is_disabled(tmp_path, session_factory):
    scheduler = build(make_settings(tmp_path, news_collect_enabled=False), session_factory)

    assert scheduler.get_job("daily_collect") is None
    assert scheduler.get_job("weekly_episode") is not None


def test_build_scheduler_does_not_start_it(tmp_path, session_factory):
    assert build(make_settings(tmp_path), session_factory).running is False


def job_call(scheduler, job_id):
    job = scheduler.get_job(job_id)
    return lambda: job.func(*job.args, **job.kwargs)


def test_weekly_job_creates_and_runs_the_episode_once_per_week(
    tmp_path, session_factory, monkeypatch
):
    patch_assembler(monkeypatch)
    world = build_world(tmp_path, first_day=datetime.now(UTC) - timedelta(days=6))
    scheduler = build(make_settings(tmp_path), session_factory, world.deps)

    job_call(scheduler, "weekly_episode")()
    job_call(scheduler, "weekly_episode")()  # segunda execução na mesma semana

    with session_factory() as session:
        episodes = session.query(Episode).all()
    assert len(episodes) == 1
    assert episodes[0].status is EpisodeStatus.PUBLISHED
    assert episodes[0].period_key is not None


def test_job_exceptions_are_logged_and_not_propagated(tmp_path, session_factory, caplog):
    world = build_world(tmp_path, source=FakeNewsSource([], fail_with=RuntimeError("fonte")))
    scheduler = build(make_settings(tmp_path), session_factory, world.deps)

    with caplog.at_level(logging.ERROR):
        job_call(scheduler, "daily_collect")()  # a coleta absorve o erro da fonte

    assert any(r.levelno == logging.ERROR for r in caplog.records)


def test_weekly_job_with_broken_deps_logs_error_and_does_not_raise(
    tmp_path, session_factory, caplog
):
    def broken_deps():
        raise RuntimeError("sem chave do Gemini")

    scheduler = jobs.build_scheduler(make_settings(tmp_path), session_factory, broken_deps)

    with caplog.at_level(logging.ERROR):
        job_call(scheduler, "weekly_episode")()

    assert any(r.levelno == logging.ERROR for r in caplog.records)


class SpyScheduler:
    def __init__(self):
        self.started = False
        self.shutdown_args: tuple | None = None

    def start(self):
        self.started = True

    def shutdown(self, wait=True):
        self.shutdown_args = (wait,)


@pytest.fixture
def spy_app(monkeypatch):
    """Troca `get_settings` e `build_scheduler` do `web/app.py` (nomes esperados nele)."""
    from techcast.web import app as app_module

    spy = SpyScheduler()
    state = {"settings": None}
    monkeypatch.setattr(app_module, "get_settings", lambda: state["settings"])
    monkeypatch.setattr(app_module, "build_scheduler", lambda *a, **k: spy)
    return app_module, spy, state


def test_lifespan_starts_and_shuts_down_the_scheduler_when_enabled(spy_app):
    app_module, spy, state = spy_app
    state["settings"] = Settings(_env_file=None, scheduler_enabled=True)

    with TestClient(app_module.app):
        assert spy.started is True
        assert spy.shutdown_args is None
    assert spy.shutdown_args == (False,)  # shutdown(wait=False)


def test_lifespan_does_not_start_the_scheduler_when_disabled(spy_app):
    app_module, spy, state = spy_app
    state["settings"] = Settings(_env_file=None, scheduler_enabled=False)

    with TestClient(app_module.app) as client:
        assert client.get("/health").status_code == 200

    assert spy.started is False
    assert spy.shutdown_args is None
