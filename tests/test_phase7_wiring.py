"""Settings, factory de distribuidores e job do poller (Fase 7)."""

import logging

from apscheduler.triggers.interval import IntervalTrigger

from techcast.config import Settings
from techcast.users.models import UserChannel
from tests.lazy import lazy
from tests.telegram_helpers import TOKEN

factory = lazy("techcast.distribution.factory")
jobs = lazy("techcast.scheduler.jobs")


def settings(tmp_path=None, **kwargs) -> Settings:
    return Settings(_env_file=None, **kwargs)


def test_settings_defaults():
    s = settings()
    assert s.telegram_bot_token is None or s.telegram_bot_token.get_secret_value() == ""
    assert s.telegram_poll_seconds == 60
    assert s.podcast_title == "TechCast"
    for name in (
        "telegram_bot_username",
        "public_base_url",
        "podcast_description",
        "podcast_image_url",
        "podcast_owner_name",
        "podcast_owner_email",
    ):
        assert hasattr(s, name), name


def test_settings_read_telegram_from_env(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("TELEGRAM_POLL_SECONDS", "15")
    s = Settings(_env_file=None)
    assert s.telegram_bot_token.get_secret_value() == TOKEN
    assert s.telegram_poll_seconds == 15
    assert TOKEN not in repr(s)


def test_factory_with_token_returns_telegram_distributor():
    distributors = factory.build_distributors(settings(telegram_bot_token=TOKEN))

    assert len(distributors) == 1
    assert distributors[0].channel is UserChannel.TELEGRAM


def test_factory_without_token_returns_empty_list_with_warning(caplog):
    caplog.set_level(logging.DEBUG)

    assert factory.build_distributors(settings()) == []
    assert any(r.levelno == logging.WARNING for r in caplog.records)


def test_factory_with_empty_token_returns_empty_list():
    assert factory.build_distributors(settings(telegram_bot_token="")) == []


def test_poller_job_registered_with_the_configured_interval(tmp_path, session_factory):
    s = Settings(
        _env_file=None,
        locks_dir=str(tmp_path / "locks"),
        telegram_bot_token=TOKEN,
        telegram_poll_seconds=30,
    )

    job = jobs.build_scheduler(s, session_factory, lambda: None).get_job("telegram_link")

    assert job is not None
    assert isinstance(job.trigger, IntervalTrigger)
    assert job.trigger.interval.total_seconds() == 30


def test_poller_job_default_interval_is_60s(tmp_path, session_factory):
    s = Settings(_env_file=None, locks_dir=str(tmp_path / "locks"), telegram_bot_token=TOKEN)

    job = jobs.build_scheduler(s, session_factory, lambda: None).get_job("telegram_link")

    assert job.trigger.interval.total_seconds() == 60


def test_poller_job_not_registered_without_token(tmp_path, session_factory):
    s = Settings(_env_file=None, locks_dir=str(tmp_path / "locks"))

    scheduler = jobs.build_scheduler(s, session_factory, lambda: None)

    assert scheduler.get_job("telegram_link") is None
    assert scheduler.get_job("weekly_episode") is not None  # os outros jobs continuam
