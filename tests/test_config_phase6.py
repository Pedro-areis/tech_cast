"""Variáveis de ambiente, `.env.example` e `pyproject.toml` da Fase 6."""

import tomllib
from pathlib import Path

from techcast.config import Settings

ROOT = Path(__file__).parents[1]
VARIABLES = [
    "SCHEDULER_ENABLED",
    "SCHEDULE_DAY_OF_WEEK",
    "SCHEDULE_HOUR",
    "SCHEDULE_MINUTE",
    "SCHEDULE_TIMEZONE",
    "NEWS_COLLECT_ENABLED",
    "NEWS_COLLECT_HOUR",
    "NEWS_MAX_ITEMS",
    "NEWS_COVERAGE_THRESHOLD",
    "LOCKS_DIR",
]


def test_defaults(monkeypatch):
    monkeypatch.delenv("SCHEDULER_ENABLED")  # o conftest a desliga nos testes

    settings = Settings(_env_file=None)

    assert settings.scheduler_enabled is True
    assert settings.schedule_day_of_week == "mon"
    assert (settings.schedule_hour, settings.schedule_minute) == (6, 0)
    assert settings.schedule_timezone == "America/Sao_Paulo"
    assert settings.news_collect_enabled is True
    assert settings.news_collect_hour == 23
    assert settings.news_max_items == 450
    assert settings.news_coverage_threshold == 0.5
    assert settings.locks_dir == "./data/locks"


def test_variables_are_read_from_the_environment(monkeypatch):
    monkeypatch.setenv("SCHEDULER_ENABLED", "false")
    monkeypatch.setenv("NEWS_MAX_ITEMS", "100")

    settings = Settings(_env_file=None)

    assert settings.scheduler_enabled is False
    assert settings.news_max_items == 100


def test_env_example_lists_the_new_variables():
    names = {
        line.split("=", 1)[0].strip().lstrip("# ")
        for line in (ROOT / ".env.example").read_text().splitlines()
    }

    assert set(VARIABLES) <= names


def test_pyproject_has_apscheduler_and_the_cli_entry_point():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]

    assert any(dep.lower().startswith("apscheduler") for dep in project["dependencies"])
    assert project["scripts"]["techcast"] == "techcast.cli:main"
