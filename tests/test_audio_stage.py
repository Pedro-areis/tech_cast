"""Etapa `synthesizing` (`audio/stage.py`) com banco em memória, TTS e storage falsos.

A montagem com ffmpeg é trocada por uma função falsa (`techcast.audio.stage.assemble_mp3`),
porque o `FakeTTSProvider` não devolve áudio de verdade. A montagem real tem os seus
testes em `test_audio_assemble.py`. Esta suposição (o nome `assemble_mp3` importado em
`stage.py`) e o formato de `AudioOptions` estão anotados no relatório da fase.
"""

import logging
from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session

from techcast.audio.assemble import AudioAssemblyError
from techcast.audio.stage import STAGE, AudioOptions, run_synthesis
from techcast.audio.storage import audio_key
from techcast.audio.tts import TTSError
from techcast.config import Settings
from techcast.episodes.models import Episode, EpisodeStage, EpisodeStatus
from techcast.episodes.state import InvalidTransitionError
from tests.fakes import FakeTTSProvider, InMemoryAudioStorage

MB = 1024 * 1024
OPTIONS = AudioOptions(
    bitrate_kbps=64, sample_rate=24000, soft_limit_mb=1, hard_limit_mb=2, ffmpeg_bin="ffmpeg"
)

SCRIPT = {
    "title": "Episódio de teste",
    "sections": [
        {"kind": "opening", "heading": "ABERTURA-TITULO", "text": "Olá 🚀 ouvintes."},
        {
            "kind": "story",
            "heading": "PAUTA-TITULO",
            "text": "Primeira pauta. Com “aspas”, R$ 5 e 50%.",
            "story_numbers": [1],
        },
        {"kind": "closing", "heading": "FIM-TITULO", "text": "Até a próxima!"},
    ],
}


class FakeAssembler:
    def __init__(self, result: bytes = b"MP3-FINAL", fail_with: Exception | None = None):
        self.result = result
        self.fail_with = fail_with
        self.calls: list[tuple[list[bytes], str, dict]] = []

    def __call__(self, parts, input_extension, **kwargs):
        self.calls.append((list(parts), input_extension, kwargs))
        if self.fail_with:
            raise self.fail_with
        return self.result


@pytest.fixture
def assembler(monkeypatch) -> FakeAssembler:
    fake = FakeAssembler()
    monkeypatch.setattr("techcast.audio.stage.assemble_mp3", fake)
    return fake


def make_episode(
    session: Session,
    status: EpisodeStatus = EpisodeStatus.SYNTHESIZING,
    script: dict | None = SCRIPT,
    period_key: str | None = "2026-W48",
) -> Episode:
    episode = Episode(
        period_key=period_key,
        period_start=datetime(2026, 11, 23, tzinfo=UTC),
        period_end=datetime(2026, 11, 30, tzinfo=UTC),
        status=status,
        script=script,
    )
    session.add(episode)
    session.commit()
    return episode


def reload(session: Session, episode: Episode) -> Episode:
    session.commit()
    session.expire_all()
    return session.get(Episode, episode.id)


def test_stage_name():
    assert STAGE == "synthesizing"


def test_options_from_settings():
    settings = Settings(
        _env_file=None,
        audio_bitrate_kbps=96,
        audio_sample_rate=44100,
        audio_soft_limit_mb=5,
        audio_hard_limit_mb=40,
        ffmpeg_bin="/opt/ffmpeg",
    )
    options = AudioOptions.from_settings(settings)
    assert options.bitrate_kbps == 96
    assert options.sample_rate == 44100
    assert options.soft_limit_mb == 5
    assert options.hard_limit_mb == 40
    assert options.ffmpeg_bin == "/opt/ffmpeg"


def test_success_saves_audio_sets_path_and_advances(session, assembler):
    episode = make_episode(session)
    tts, storage = FakeTTSProvider(), InMemoryAudioStorage()

    assert run_synthesis(episode, tts, storage, OPTIONS) is True

    loaded = reload(session, episode)
    assert loaded.status is EpisodeStatus.DISTRIBUTING
    assert loaded.audio_path
    assert storage.files == {"techcast-2026-W48.mp3": b"MP3-FINAL"}
    assert "techcast-2026-W48.mp3" in loaded.audio_path
    assert loaded.failed_stage is None and loaded.error_message is None


def test_reads_only_section_texts_in_order_and_never_headings(session, assembler):
    episode = make_episode(session)
    tts = FakeTTSProvider()

    run_synthesis(episode, tts, InMemoryAudioStorage(), OPTIONS)

    spoken = " ".join(tts.calls)
    assert "Olá 🚀 ouvintes." in spoken
    assert spoken.index("Olá") < spoken.index("Primeira pauta") < spoken.index("Até a próxima")
    assert "TITULO" not in spoken


def test_parts_respect_tts_max_chars_and_are_assembled_in_order(session, assembler):
    long_text = " ".join(f"Frase número {n} do roteiro." for n in range(60))
    script = {
        **SCRIPT,
        "sections": [{**SCRIPT["sections"][0], "text": long_text}] + SCRIPT["sections"][1:],
    }
    episode = make_episode(session, script=script)
    tts = FakeTTSProvider(max_chars=200)  # o fake levanta ValueError se passar do limite

    assert run_synthesis(episode, tts, InMemoryAudioStorage(), OPTIONS) is True

    assert len(tts.calls) > 1
    parts, extension, kwargs = assembler.calls[0]
    assert parts == [f"<audio:{text}>".encode() for text in tts.calls]
    assert extension == "mp3"
    assert kwargs["bitrate_kbps"] == 64
    assert kwargs["sample_rate"] == 24000


def test_ffmpeg_bin_option_is_forwarded(session, assembler):
    episode = make_episode(session)
    options = AudioOptions(
        bitrate_kbps=96, sample_rate=44100, soft_limit_mb=1, hard_limit_mb=2, ffmpeg_bin="/x/ff"
    )

    run_synthesis(episode, FakeTTSProvider(), InMemoryAudioStorage(), options)

    kwargs = assembler.calls[0][2]
    assert kwargs["bitrate_kbps"] == 96
    assert kwargs["sample_rate"] == 44100
    assert kwargs["ffmpeg_bin"] == "/x/ff"


def test_manual_episode_uses_id_in_key(session, assembler):
    episode = make_episode(session, period_key=None)
    storage = InMemoryAudioStorage()

    run_synthesis(episode, FakeTTSProvider(), storage, OPTIONS)

    assert list(storage.files) == [audio_key(episode)]
    assert audio_key(episode) == f"techcast-manual-{episode.id}.mp3"


def test_tts_failure_in_the_middle_fails_stage_and_writes_nothing(session, assembler):
    episode = make_episode(session)
    tts = FakeTTSProvider(fail_with=TTSError("serviço fora do ar"))
    storage = InMemoryAudioStorage()

    assert run_synthesis(episode, tts, storage, OPTIONS) is False

    loaded = reload(session, episode)
    assert loaded.status is EpisodeStatus.FAILED
    assert loaded.failed_stage is EpisodeStage.SYNTHESIZING
    assert "serviço fora do ar" in loaded.error_message
    assert loaded.audio_path is None
    assert storage.files == {}
    assert assembler.calls == []


def test_second_part_failing_leaves_no_partial_file(session, assembler):
    class FailsOnSecond(FakeTTSProvider):
        def synthesize(self, text):
            if len(self.calls) >= 1:
                raise TTSError("parte 2 falhou")
            return super().synthesize(text)

    long_text = " ".join(f"Frase número {n} do roteiro." for n in range(30))
    script = {
        **SCRIPT,
        "sections": [{**SCRIPT["sections"][0], "text": long_text}] + SCRIPT["sections"][1:],
    }
    episode = make_episode(session, script=script)
    storage = InMemoryAudioStorage()

    assert run_synthesis(episode, FailsOnSecond(max_chars=200), storage, OPTIONS) is False

    assert reload(session, episode).failed_stage is EpisodeStage.SYNTHESIZING
    assert storage.files == {}


def test_assembly_failure_fails_stage(session, monkeypatch):
    monkeypatch.setattr(
        "techcast.audio.stage.assemble_mp3",
        FakeAssembler(fail_with=AudioAssemblyError("ffmpeg não encontrado")),
    )
    episode = make_episode(session)
    storage = InMemoryAudioStorage()

    assert run_synthesis(episode, FakeTTSProvider(), storage, OPTIONS) is False

    loaded = reload(session, episode)
    assert loaded.status is EpisodeStatus.FAILED
    assert loaded.failed_stage is EpisodeStage.SYNTHESIZING
    assert "ffmpeg" in loaded.error_message
    assert loaded.audio_path is None
    assert storage.files == {}


@pytest.mark.parametrize(
    "script",
    [
        None,
        {"title": "sem seções"},
        {"title": "curto", "sections": SCRIPT["sections"][:2]},
        {"title": "vazio", "sections": [{**s, "text": ""} for s in SCRIPT["sections"]]},
    ],
)
def test_invalid_script_fails_stage(session, assembler, script):
    episode = make_episode(session, script=script)
    tts, storage = FakeTTSProvider(), InMemoryAudioStorage()

    assert run_synthesis(episode, tts, storage, OPTIONS) is False

    loaded = reload(session, episode)
    assert loaded.status is EpisodeStatus.FAILED
    assert loaded.failed_stage is EpisodeStage.SYNTHESIZING
    assert loaded.audio_path is None
    assert tts.calls == [] and storage.files == {}


def test_mp3_above_hard_limit_fails_and_is_not_saved(session, monkeypatch):
    monkeypatch.setattr("techcast.audio.stage.assemble_mp3", FakeAssembler(result=b"x" * (3 * MB)))
    episode = make_episode(session)
    storage = InMemoryAudioStorage()

    assert run_synthesis(episode, FakeTTSProvider(), storage, OPTIONS) is False

    loaded = reload(session, episode)
    assert loaded.status is EpisodeStatus.FAILED
    assert loaded.failed_stage is EpisodeStage.SYNTHESIZING
    assert loaded.audio_path is None
    assert storage.files == {}


def test_mp3_above_soft_limit_only_warns(session, monkeypatch, caplog):
    monkeypatch.setattr(
        "techcast.audio.stage.assemble_mp3", FakeAssembler(result=b"x" * (3 * MB // 2))
    )
    episode = make_episode(session)
    storage = InMemoryAudioStorage()

    with caplog.at_level(logging.WARNING):
        assert run_synthesis(episode, FakeTTSProvider(), storage, OPTIONS) is True

    assert reload(session, episode).status is EpisodeStatus.DISTRIBUTING
    assert len(storage.files["techcast-2026-W48.mp3"]) == 3 * MB // 2
    assert any(r.levelno == logging.WARNING for r in caplog.records)


def test_mp3_below_soft_limit_does_not_warn(session, assembler, caplog):
    episode = make_episode(session)
    with caplog.at_level(logging.WARNING):
        run_synthesis(episode, FakeTTSProvider(), InMemoryAudioStorage(), OPTIONS)
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


@pytest.mark.parametrize(
    "status",
    [
        EpisodeStatus.PENDING,
        EpisodeStatus.RESEARCHING,
        EpisodeStatus.SCRIPTING,
        EpisodeStatus.DISTRIBUTING,
        EpisodeStatus.PUBLISHED,
        EpisodeStatus.FAILED,
    ],
)
def test_wrong_status_raises_invalid_transition(session, assembler, status):
    episode = make_episode(session)
    episode.status = status
    if status is EpisodeStatus.FAILED:
        episode.failed_stage = EpisodeStage.SCRIPTING
    session.commit()
    tts, storage = FakeTTSProvider(), InMemoryAudioStorage()

    with pytest.raises(InvalidTransitionError):
        run_synthesis(episode, tts, storage, OPTIONS)
    assert tts.calls == [] and storage.files == {}


def test_reprocessing_overwrites_previous_file(session, assembler):
    storage = InMemoryAudioStorage()
    storage.save("techcast-2026-W48.mp3", b"ANTIGO")
    episode = make_episode(session)

    assert run_synthesis(episode, FakeTTSProvider(), storage, OPTIONS) is True

    assert storage.files == {"techcast-2026-W48.mp3": b"MP3-FINAL"}


def test_stage_does_not_commit(session, assembler):
    episode = make_episode(session)

    run_synthesis(episode, FakeTTSProvider(), InMemoryAudioStorage(), OPTIONS)
    session.rollback()  # sem commit da etapa, as mudanças se perdem

    assert session.get(Episode, episode.id).status is EpisodeStatus.SYNTHESIZING


def test_storage_oserror_fails_stage(session, assembler):
    class BrokenStorage(InMemoryAudioStorage):
        def save(self, key, data):
            raise OSError("disco cheio")

    episode = make_episode(session)

    assert run_synthesis(episode, FakeTTSProvider(), BrokenStorage(), OPTIONS) is False

    loaded = reload(session, episode)
    assert loaded.failed_stage is EpisodeStage.SYNTHESIZING
    assert "disco cheio" in loaded.error_message
    assert loaded.audio_path is None
