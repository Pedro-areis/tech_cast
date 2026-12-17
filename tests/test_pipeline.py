"""`run_episode` (`episodes/pipeline.py`): o pipeline completo com provedores falsos."""

import dataclasses
import json
import logging
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from sqlalchemy import func, select

from techcast.audio.stage import AudioOptions
from techcast.audio.storage import LocalAudioStorage, audio_key
from techcast.audio.tts import TTSError
from techcast.config import Settings
from techcast.episodes.models import (
    Delivery,
    EpisodeNewsItem,
    EpisodeStage,
    EpisodeStatus,
    Story,
)
from techcast.logging import configure_logging
from tests.fakes import FakeDistributor, FakeLLMProvider, FakeNewsSource, FakeTTSProvider
from tests.lazy import lazy
from tests.pipeline_world import (
    MP3,
    add_episode,
    add_user,
    build_world,
    collected_news,
    load_episode,
    patch_assembler,
)
from tests.test_audio_stage import SCRIPT
from tests.test_content_generation import curation_json, script_json

pipeline = lazy("techcast.episodes.pipeline")
service = lazy("techcast.episodes.service")
locks = lazy("techcast.episodes.locks")


@pytest.fixture(autouse=True)
def _assembler(monkeypatch):
    patch_assembler(monkeypatch)


@pytest.fixture
def locks_dir(tmp_path) -> Path:
    return tmp_path / "locks"


def run(session_factory, episode_id, world, locks_dir):
    return pipeline.run_episode(session_factory, episode_id, world.deps, locks_dir)


def nothing_called(world) -> bool:
    return not (world.source.calls or world.llm.calls or world.tts.calls or world.distributor.sent)


def test_pending_episode_goes_to_published_with_all_artifacts(session_factory, tmp_path, locks_dir):
    world = build_world(tmp_path)
    user_id = add_user(session_factory)
    episode_id = add_episode(session_factory)

    status = run(session_factory, episode_id, world, locks_dir)

    assert status is EpisodeStatus.PUBLISHED
    episode = load_episode(session_factory, episode_id)
    assert episode.status is EpisodeStatus.PUBLISHED
    assert episode.script["title"] == "Episódio"
    assert episode.audio_path
    assert world.storage.load(audio_key(episode)) == MP3
    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(EpisodeNewsItem)) == 4
        assert session.scalar(select(func.count()).select_from(Story)) == 2
        (delivery,) = session.scalars(select(Delivery)).all()
        assert (delivery.user_id, delivery.status.value) == (user_id, "sent")
    assert world.distributor.episodes[0].audio == MP3


def test_published_episode_is_a_noop(session_factory, tmp_path, locks_dir):
    world = build_world(tmp_path)
    episode_id = add_episode(session_factory, EpisodeStatus.PUBLISHED)

    assert run(session_factory, episode_id, world, locks_dir) is EpisodeStatus.PUBLISHED
    assert nothing_called(world)


def test_failed_episode_does_not_run_and_returns_failed(session_factory, tmp_path, locks_dir):
    world = build_world(tmp_path)
    episode_id = add_episode(
        session_factory,
        EpisodeStatus.FAILED,
        failed_stage=EpisodeStage.SCRIPTING,
        error_message="x",
    )

    assert run(session_factory, episode_id, world, locks_dir) is EpisodeStatus.FAILED
    assert nothing_called(world)
    assert load_episode(session_factory, episode_id).status is EpisodeStatus.FAILED


def test_tts_failure_then_retry_resumes_without_redoing_research_and_llm(
    session_factory, tmp_path, locks_dir
):
    world = build_world(tmp_path, tts=FakeTTSProvider(fail_with=TTSError("voz fora do ar")))
    episode_id = add_episode(session_factory)

    status = run(session_factory, episode_id, world, locks_dir)

    assert status is EpisodeStatus.FAILED
    failed = load_episode(session_factory, episode_id)
    assert failed.failed_stage is EpisodeStage.SYNTHESIZING
    assert "voz fora do ar" in failed.error_message
    source_calls, llm_calls = len(world.source.calls), len(world.llm.calls)
    assert (source_calls, llm_calls) == (1, 2)

    with session_factory() as session:
        service.retry_episode(session, episode_id)
    fixed = build_world(tmp_path, source=world.source, llm=world.llm)
    status = run(session_factory, episode_id, fixed, locks_dir)

    assert status is EpisodeStatus.PUBLISHED
    assert len(world.source.calls) == source_calls  # pesquisa não refeita
    assert len(world.llm.calls) == llm_calls  # LLM não chamado de novo
    assert fixed.tts.calls  # só a síntese rodou


def _boom_research(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr("techcast.episodes.pipeline.run_research", boom)
    return {}


@pytest.mark.parametrize("stage", list(EpisodeStage))
def test_unexpected_exception_in_any_stage_ends_failed_with_the_stage(
    stage, session_factory, tmp_path, locks_dir, monkeypatch, caplog
):
    overrides = {}
    if stage is EpisodeStage.RESEARCHING:
        _boom_research(monkeypatch)
    elif stage is EpisodeStage.SCRIPTING:
        overrides["llm"] = FakeLLMProvider([RuntimeError("boom")])
    elif stage is EpisodeStage.SYNTHESIZING:
        overrides["tts"] = FakeTTSProvider(fail_with=RuntimeError("boom"))
    else:

        class ExplodingStorage(LocalAudioStorage):
            def load(self, key):
                raise RuntimeError("boom")

        overrides["storage"] = ExplodingStorage(tmp_path / "audio")
    world = build_world(tmp_path, **overrides)
    add_user(session_factory)
    episode_id = add_episode(session_factory)

    with caplog.at_level(logging.ERROR):
        status = run(session_factory, episode_id, world, locks_dir)

    assert status is EpisodeStatus.FAILED
    episode = load_episode(session_factory, episode_id)
    assert episode.status is EpisodeStatus.FAILED  # nunca preso num status de etapa
    assert episode.failed_stage is stage
    assert "erro inesperado" in episode.error_message
    assert "RuntimeError" in episode.error_message
    assert len(episode.error_message) <= 500
    assert any(r.levelno == logging.ERROR and r.exc_info for r in caplog.records)


@pytest.mark.parametrize(
    "status", [EpisodeStatus.RESEARCHING, EpisodeStatus.SYNTHESIZING, EpisodeStatus.DISTRIBUTING]
)
def test_episode_stuck_in_a_stage_status_resumes_from_it(
    status, session_factory, tmp_path, locks_dir
):
    world = build_world(tmp_path)
    add_user(session_factory)
    fields = {}
    if status is not EpisodeStatus.RESEARCHING:
        fields["script"] = SCRIPT
    if status is EpisodeStatus.DISTRIBUTING:
        fields["audio_path"] = world.storage.save("techcast-manual-1.mp3", MP3)
    episode_id = add_episode(session_factory, status, **fields)
    assert episode_id == 1

    result = run(session_factory, episode_id, world, locks_dir)

    assert result is EpisodeStatus.PUBLISHED
    ran_research = bool(world.source.calls)
    ran_llm = bool(world.llm.calls)
    ran_tts = bool(world.tts.calls)
    assert (ran_research, ran_llm) == (status is EpisodeStatus.RESEARCHING,) * 2
    assert ran_tts == (status in (EpisodeStatus.RESEARCHING, EpisodeStatus.SYNTHESIZING))
    assert len(world.distributor.sent) == 1


def test_status_is_committed_before_and_after_each_stage(session_factory, tmp_path, locks_dir):
    """Cada fake lê o status do banco por outra sessão no momento em que é chamado: se o
    pipeline só gravasse no fim, todos veriam `pending`."""
    seen: dict[str, str] = {}
    holder: dict[str, int] = {}

    def db_status() -> str:
        return load_episode(session_factory, holder["id"]).status.value

    class WatchedSource(FakeNewsSource):
        def fetch(self, start, end):
            seen["research"] = db_status()
            return super().fetch(start, end)

    class WatchedLLM(FakeLLMProvider):
        def complete(self, prompt, *, json_schema=None):
            seen.setdefault("scripting", db_status())
            return super().complete(prompt, json_schema=json_schema)

    class WatchedTTS(FakeTTSProvider):
        def synthesize(self, text):
            seen.setdefault("synthesizing", db_status())
            return super().synthesize(text)

    class WatchedDistributor(FakeDistributor):
        def deliver(self, episode, recipient):
            seen["distributing"] = db_status()
            super().deliver(episode, recipient)

    world = build_world(
        tmp_path,
        source=WatchedSource(collected_news()),
        llm=WatchedLLM([curation_json(), script_json()]),
        tts=WatchedTTS(),
        distributor=WatchedDistributor(),
    )
    add_user(session_factory)
    holder["id"] = add_episode(session_factory)

    run(session_factory, holder["id"], world, locks_dir)

    assert seen == {
        "research": "researching",
        "scripting": "scripting",
        "synthesizing": "synthesizing",
        "distributing": "distributing",
    }
    assert load_episode(session_factory, holder["id"]).status is EpisodeStatus.PUBLISHED


def test_logs_from_inside_a_provider_carry_episode_id_and_stage(
    session_factory, tmp_path, locks_dir, capsys
):
    class ChattyTTS(FakeTTSProvider):
        def synthesize(self, text):
            logging.getLogger("techcast.audio.edge").warning("tentativa 1 falhou")
            return super().synthesize(text)

    root = logging.getLogger()
    saved = root.handlers[:], root.level
    configure_logging("INFO")
    try:
        world = build_world(tmp_path, tts=ChattyTTS())
        episode_id = add_episode(session_factory)
        run(session_factory, episode_id, world, locks_dir)
        lines = capsys.readouterr().out.splitlines()
    finally:
        root.handlers[:], root.level = saved

    records = [json.loads(line) for line in lines if line.startswith("{")]
    chatty = [r for r in records if r["message"] == "tentativa 1 falhou"]
    assert chatty
    assert all(r["episode_id"] == episode_id and r["stage"] == "synthesizing" for r in chatty)


def test_second_run_while_first_holds_the_lock_raises_busy_and_changes_nothing(
    session_factory, tmp_path, locks_dir
):
    entered, release = threading.Event(), threading.Event()

    class BlockingSource(FakeNewsSource):
        def fetch(self, start, end):
            entered.set()
            assert release.wait(20)
            return super().fetch(start, end)

    first = build_world(tmp_path, source=BlockingSource(collected_news()))
    second = build_world(tmp_path)
    episode_id = add_episode(session_factory)
    outcome: list = []
    thread = threading.Thread(
        target=lambda: outcome.append(run(session_factory, episode_id, first, locks_dir))
    )
    thread.start()
    try:
        assert entered.wait(10)
        with pytest.raises(locks.EpisodeBusyError):
            run(session_factory, episode_id, second, locks_dir)
        assert nothing_called(second)
        assert load_episode(session_factory, episode_id).status is EpisodeStatus.RESEARCHING
    finally:
        release.set()
        thread.join(30)

    assert outcome == [EpisodeStatus.PUBLISHED]


def test_run_while_another_process_holds_the_lock_raises_busy(session_factory, tmp_path, locks_dir):
    world = build_world(tmp_path)
    episode_id = add_episode(session_factory)
    locks_dir.mkdir()
    holder = (
        "import fcntl, sys, time\n"
        "f = open(sys.argv[1], 'a+')\n"
        "fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
        "print('locked', flush=True)\n"
        "time.sleep(60)\n"
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", holder, str(locks_dir / f"episode-{episode_id}.lock")],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert proc.stdout.readline().strip() == "locked"
        with pytest.raises(locks.EpisodeBusyError):
            run(session_factory, episode_id, world, locks_dir)
    finally:
        proc.kill()
        proc.wait(10)

    assert nothing_called(world)
    assert load_episode(session_factory, episode_id).status is EpisodeStatus.PENDING


def test_deps_accept_optional_options():
    deps = pipeline.PipelineDeps(
        news_source=FakeNewsSource([]),
        llm=FakeLLMProvider([]),
        tts=FakeTTSProvider(),
        storage=None,
        distributors=[],
    )

    assert (deps.research_options, deps.generation_options, deps.audio_options) == (
        None,
        None,
        None,
    )
    assert dataclasses.is_dataclass(deps)
    assert isinstance(AudioOptions(), AudioOptions)


def test_build_pipeline_deps_uses_factories_and_no_distributors_yet(tmp_path):
    settings = Settings(
        _env_file=None,
        gemini_api_key="k",
        audio_dir=str(tmp_path / "audio"),
        news_feeds_file=str(Path(__file__).parents[1] / "config" / "feeds.toml"),
    )

    deps = pipeline.build_pipeline_deps(settings)

    assert deps.distributors == []
    assert deps.news_source is not None and deps.llm is not None
    assert deps.tts is not None and deps.storage is not None
