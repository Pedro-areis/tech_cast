"""Áudio real: edge-tts de verdade + ffmpeg. Fora da suíte padrão.

Rodar: uv run pytest -m live tests/test_audio_live.py -s

Precisa de internet e de ffmpeg/ffprobe instalados. Sintetiza o roteiro gravado em
`tests/fixtures/llm/` e confere um MP3 único de 12 a 15 minutos e com menos de 10 MB.
O MP3 sai em `data/live/episode.mp3` (fora do git).
"""

import json
import shutil
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from techcast.audio.factory import build_tts_provider
from techcast.audio.stage import AudioOptions, run_synthesis
from techcast.audio.storage import LocalAudioStorage, audio_key
from techcast.config import Settings
from techcast.content.generation import GenerationOptions, generate
from techcast.content.schemas import SourceItem
from techcast.episodes.models import Episode, EpisodeStatus
from tests.fakes import FakeLLMProvider

ROOT = Path(__file__).parents[1]
FIXTURE = Path(__file__).parent / "fixtures" / "llm" / "gemini_week.json"


def recorded_script() -> tuple[dict, datetime, datetime]:
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    items = [
        SourceItem(
            id=i["id"],
            title=i["title"],
            source_name=i["source_name"],
            published_at=datetime.fromisoformat(i["published_at"]),
            summary="",
        )
        for i in data["items"]
    ]
    start = datetime.fromisoformat(data["period_start"])
    end = datetime.fromisoformat(data["period_end"])
    result = generate(
        items,
        FakeLLMProvider(data["responses"]),
        period_start=start,
        period_end=end,
        options=GenerationOptions(),
    )
    return result.script.model_dump(mode="json"), start, end


@pytest.mark.live
@pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe não instalados (sudo apt install ffmpeg)",
)
def test_recorded_script_becomes_single_mp3_of_12_to_15_minutes(session: Session):
    settings = Settings()
    script, start, end = recorded_script()
    episode = Episode(
        period_key="2026-W99",
        period_start=start,
        period_end=end.astimezone(UTC),
        status=EpisodeStatus.SYNTHESIZING,
        script=script,
    )
    session.add(episode)
    session.commit()
    out_dir = ROOT / "data" / "live"
    storage = LocalAudioStorage(out_dir)

    started = time.monotonic()
    ok = run_synthesis(
        episode, build_tts_provider(settings), storage, AudioOptions.from_settings(settings)
    )
    elapsed = time.monotonic() - started

    assert ok, episode.error_message
    mp3 = out_dir / audio_key(episode)
    duration = float(
        subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=nw=1:nk=1",
                str(mp3),
            ],
            capture_output=True,
            check=True,
            text=True,
        ).stdout  # fmt: skip
    )
    size_mb = mp3.stat().st_size / (1024 * 1024)
    print(f"\n{duration / 60:.1f} min, {size_mb:.1f} MB, síntese em {elapsed:.0f} s -> {mp3}")
    assert 12 * 60 <= duration <= 15 * 60
    assert size_mb < 10
    assert episode.status is EpisodeStatus.DISTRIBUTING
