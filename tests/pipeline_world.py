"""Cenário compartilhado pelos testes do pipeline, da CLI e do agendador (Fase 6):
provedores falsos que levam um episódio de `pending` a `published`."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy.orm import sessionmaker

from techcast.audio.stage import AudioOptions
from techcast.audio.storage import LocalAudioStorage
from techcast.episodes.models import Episode, EpisodeStatus
from techcast.news.sources import CollectedNews
from techcast.users.models import User
from tests.fakes import FakeDistributor, FakeLLMProvider, FakeNewsSource, FakeTTSProvider
from tests.test_content_generation import OPTIONS, curation_json, script_json

MP3 = b"MP3-FINAL"
START = datetime(2026, 11, 23, tzinfo=UTC)
END = datetime(2026, 11, 30, tzinfo=UTC)

TITLES = [
    ("Apple lança iPhone dobrável", "Tecnoblog"),
    ("iPhone Fold é oficial", "The Verge"),
    ("Falha crítica no OpenSSL", "BleepingComputer"),
    ("Oferta: fone com 50% off", "Canaltech"),
]


def collected_news(first_day: datetime = START) -> list[CollectedNews]:
    """4 notícias em dias seguidos a partir de `first_day`: a numeração do prompt (1 a 4)
    segue a ordem de publicação, como espera `curation_json`."""
    return [
        CollectedNews(
            title=title,
            url=f"https://example.com/{n}",
            source_name=source,
            published_at=first_day + timedelta(days=n, hours=12),
            summary=f"Resumo de {title}",
        )
        for n, (title, source) in enumerate(TITLES)
    ]


@dataclass
class World:
    """Os fakes de um pipeline completo; guarda-os para o teste conferir as chamadas."""

    source: FakeNewsSource
    llm: FakeLLMProvider
    tts: FakeTTSProvider
    distributor: FakeDistributor
    storage: LocalAudioStorage
    deps: object = field(init=False)


def build_world(tmp_path: Path, first_day: datetime = START, **overrides) -> World:
    from techcast.episodes.pipeline import PipelineDeps

    parts = {
        "source": FakeNewsSource(collected_news(first_day)),
        "llm": FakeLLMProvider([curation_json(), script_json()]),
        "tts": FakeTTSProvider(),
        "distributor": FakeDistributor(),
        "storage": LocalAudioStorage(tmp_path / "audio"),
    }
    parts.update(overrides)
    world = World(**parts)
    world.deps = PipelineDeps(
        news_source=world.source,
        llm=world.llm,
        tts=world.tts,
        storage=world.storage,
        distributors=[world.distributor],
        generation_options=OPTIONS,
        audio_options=AudioOptions(),
    )
    return world


def add_user(session_factory: sessionmaker, n: int = 1) -> int:
    with session_factory() as session:
        user = User(name=f"Usuário {n}", email=f"u{n}@example.com", channel_address=f"900{n}")
        session.add(user)
        session.commit()
        return user.id


def add_episode(
    session_factory: sessionmaker,
    status: EpisodeStatus = EpisodeStatus.PENDING,
    start: datetime = START,
    end: datetime = END,
    **fields,
) -> int:
    with session_factory() as session:
        episode = Episode(period_start=start, period_end=end, status=status, **fields)
        session.add(episode)
        session.commit()
        return episode.id


def load_episode(session_factory: sessionmaker, episode_id: int) -> Episode:
    """Relê o episódio numa sessão nova (só o que foi gravado com commit aparece)."""
    with session_factory() as session:
        return session.get(Episode, episode_id)


def patch_assembler(monkeypatch) -> None:
    """Troca a montagem com ffmpeg por uma função falsa: o TTS falso não gera áudio real."""
    monkeypatch.setattr("techcast.audio.stage.assemble_mp3", lambda parts, ext, **kw: MP3)
