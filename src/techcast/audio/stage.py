"""Etapa `synthesizing`: roteiro -> partes -> TTS -> MP3 único -> storage (RF15 a RF17).

Como `content/stage.py`, não faz commit. Em falha, marca o episódio como `failed` em
`synthesizing`, deixa `audio_path` vazio e não grava nada no storage: o arquivo só é
gravado depois de a montagem e o limite de tamanho passarem.
"""

import logging
from dataclasses import dataclass
from typing import Self

from pydantic import ValidationError

from techcast.audio.assemble import AudioAssemblyError, assemble_mp3
from techcast.audio.storage import AudioStorage, audio_key
from techcast.audio.text import speech_paragraphs, split_text
from techcast.audio.tts import TTSError, TTSProvider
from techcast.config import Settings
from techcast.content.schemas import Script
from techcast.episodes import state
from techcast.episodes.models import Episode, EpisodeStatus

logger = logging.getLogger(__name__)

STAGE = "synthesizing"
MB = 1024 * 1024


@dataclass(frozen=True)
class AudioOptions:
    bitrate_kbps: int = 64
    sample_rate: int = 24000
    soft_limit_mb: float = 10
    hard_limit_mb: float = 50
    ffmpeg_bin: str = "ffmpeg"

    @classmethod
    def from_settings(cls, settings: Settings) -> Self:
        return cls(
            bitrate_kbps=settings.audio_bitrate_kbps,
            sample_rate=settings.audio_sample_rate,
            soft_limit_mb=settings.audio_soft_limit_mb,
            hard_limit_mb=settings.audio_hard_limit_mb,
            ffmpeg_bin=settings.ffmpeg_bin,
        )


def run_synthesis(
    episode: Episode,
    tts: TTSProvider,
    storage: AudioStorage,
    options: AudioOptions | None = None,
) -> bool:
    """Executa a etapa. Devolve `True` se o MP3 foi gravado, `False` se falhou."""
    if episode.status is not EpisodeStatus.SYNTHESIZING:
        raise state.InvalidTransitionError(episode, "sintetizar áudio de")
    options = options or AudioOptions()
    log_extra = {"episode_id": episode.id, "stage": STAGE}
    try:
        script = Script.model_validate(episode.script)
        parts = split_text(speech_paragraphs(script), tts.max_chars)
        if not parts:
            raise ValueError("roteiro sem texto para ler")
        audio_parts = [tts.synthesize(part) for part in parts]
        mp3 = assemble_mp3(
            audio_parts,
            tts.file_extension,
            bitrate_kbps=options.bitrate_kbps,
            sample_rate=options.sample_rate,
            ffmpeg_bin=options.ffmpeg_bin,
        )
        size_mb = len(mp3) / MB
        if size_mb > options.hard_limit_mb:
            raise AudioAssemblyError(
                f"MP3 com {size_mb:.1f} MB passa do limite de {options.hard_limit_mb} MB"
            )
    except (TTSError, AudioAssemblyError, ValidationError, ValueError) as exc:
        logger.error(
            "etapa falhou",
            extra={**log_extra, "error_type": type(exc).__name__, "error": str(exc)[:500]},
        )
        state.fail(episode, f"{type(exc).__name__}: {str(exc)[:500]}")
        return False

    if size_mb > options.soft_limit_mb:
        logger.warning(
            "MP3 acima do tamanho recomendado",
            extra={
                **log_extra,
                "size_mb": round(size_mb, 1),
                "soft_limit_mb": options.soft_limit_mb,
            },
        )
    try:
        key = audio_key(episode)
        storage.save(key, mp3)
    except OSError as exc:
        logger.error(
            "etapa falhou",
            extra={**log_extra, "error_type": type(exc).__name__, "error": str(exc)[:500]},
        )
        state.fail(episode, f"{type(exc).__name__}: {str(exc)[:500]}")
        return False
    # Decisão 47: guarda a key do storage (não o caminho da máquina): `load`, o feed e
    # a distribuição usam a key.
    episode.audio_path = key
    state.advance(episode)
    logger.info(
        "etapa concluída",
        extra={**log_extra, "parts": len(parts), "size_mb": round(size_mb, 2)},
    )
    return True
