"""CLI (`techcast.cli:main`): `techcast episode run|retry` com fakes.

Pontos de injeção que estes testes esperam em `techcast/cli.py` (nomes de módulo,
substituídos com `monkeypatch`): `get_settings`, `SessionLocal` (a fábrica de sessões) e
`build_pipeline_deps`. Com isso a CLI nunca toca no banco real (`data/`) nem em rede.
`main(argv)` pode devolver o código de saída ou levantar `SystemExit`; o teste aceita os dois.
"""

import fcntl
import importlib
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from techcast.audio.tts import TTSError
from techcast.config import Settings
from techcast.episodes.models import Episode, EpisodeStage, EpisodeStatus
from tests.fakes import FakeTTSProvider
from tests.pipeline_world import (
    add_episode,
    build_world,
    load_episode,
    patch_assembler,
)


@pytest.fixture
def cli(monkeypatch, session_factory, tmp_path):
    module = importlib.import_module("techcast.cli")
    settings = Settings(_env_file=None, locks_dir=str(tmp_path / "locks"))
    monkeypatch.setattr(module, "get_settings", lambda: settings)
    monkeypatch.setattr(module, "SessionLocal", session_factory)
    patch_assembler(monkeypatch)

    def use_world(world):
        monkeypatch.setattr(module, "build_pipeline_deps", lambda _settings: world.deps)

    module.use_world = use_world
    return module


def run_cli(cli, capsys, *argv: str) -> tuple[int, str]:
    try:
        code = cli.main(list(argv))
    except SystemExit as exc:
        code = exc.code
    return (code or 0), capsys.readouterr().out


def all_episodes(session_factory) -> list[Episode]:
    with session_factory() as session:
        return list(session.scalars(select(Episode).order_by(Episode.id)))


def test_manual_run_publishes_and_prints_id_and_status(cli, capsys, session_factory, tmp_path):
    world = build_world(tmp_path, first_day=datetime.now(UTC) - timedelta(days=5))
    cli.use_world(world)

    code, out = run_cli(cli, capsys, "episode", "run", "--manual")

    (episode,) = all_episodes(session_factory)
    assert code == 0
    assert episode.status is EpisodeStatus.PUBLISHED
    assert episode.period_key is None
    assert f"{episode.id}" in out and "published" in out
    assert len(out.strip().splitlines()) == 1


def test_manual_run_uses_the_days_option(cli, capsys, session_factory, tmp_path):
    world = build_world(tmp_path)
    cli.use_world(world)

    run_cli(cli, capsys, "episode", "run", "--manual", "--days", "3")

    start, end = world.source.calls[0]
    assert end - start == timedelta(days=3)


def test_failed_run_exits_with_1(cli, capsys, session_factory, tmp_path):
    world = build_world(
        tmp_path,
        first_day=datetime.now(UTC) - timedelta(days=5),
        tts=FakeTTSProvider(fail_with=TTSError("voz fora do ar")),
    )
    cli.use_world(world)

    code, out = run_cli(cli, capsys, "episode", "run", "--manual")

    (episode,) = all_episodes(session_factory)
    assert code == 1
    assert episode.failed_stage is EpisodeStage.SYNTHESIZING
    assert "failed" in out and str(episode.id) in out


def test_retry_runs_the_failed_episode_to_the_end(cli, capsys, session_factory, tmp_path):
    first = build_world(
        tmp_path,
        first_day=datetime.now(UTC) - timedelta(days=5),
        tts=FakeTTSProvider(fail_with=TTSError("voz fora do ar")),
    )
    cli.use_world(first)
    run_cli(cli, capsys, "episode", "run", "--manual")
    (failed,) = all_episodes(session_factory)
    second = build_world(tmp_path, source=first.source, llm=first.llm)
    cli.use_world(second)

    code, out = run_cli(cli, capsys, "episode", "retry", str(failed.id))

    assert code == 0
    assert load_episode(session_factory, failed.id).status is EpisodeStatus.PUBLISHED
    assert "published" in out


def test_retry_of_unknown_episode_exits_with_2(cli, capsys, tmp_path):
    cli.use_world(build_world(tmp_path))

    code, _out = run_cli(cli, capsys, "episode", "retry", "999")

    assert code == 2


def test_busy_episode_exits_with_2(cli, capsys, session_factory, tmp_path):
    world = build_world(tmp_path)
    cli.use_world(world)
    episode_id = add_episode(
        session_factory,
        EpisodeStatus.FAILED,
        failed_stage=EpisodeStage.SYNTHESIZING,
        error_message="x",
    )
    locks_dir = tmp_path / "locks"
    locks_dir.mkdir()
    with open(locks_dir / f"episode-{episode_id}.lock", "a+") as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)

        code, _out = run_cli(cli, capsys, "episode", "retry", str(episode_id))

    assert code == 2
    assert world.tts.calls == []


def test_scheduled_run_twice_in_the_same_week_reuses_the_published_episode(
    cli, capsys, session_factory, tmp_path
):
    world = build_world(tmp_path, first_day=datetime.now(UTC) - timedelta(days=5))
    cli.use_world(world)

    code1, _ = run_cli(cli, capsys, "episode", "run")
    calls_after_first = len(world.source.calls)
    code2, out2 = run_cli(cli, capsys, "episode", "run")

    episodes = all_episodes(session_factory)
    assert (code1, code2) == (0, 0)
    assert len(episodes) == 1
    assert episodes[0].period_key is not None
    assert episodes[0].status is EpisodeStatus.PUBLISHED
    assert len(world.source.calls) == calls_after_first  # não rodou de novo
    assert str(episodes[0].id) in out2
