"""Monta o provedor de TTS a partir da configuração (ADR 0002)."""

from techcast.audio.edge import EdgeTTSProvider
from techcast.audio.tts import TTSProvider
from techcast.config import Settings


def build_tts_provider(settings: Settings) -> TTSProvider:
    provider = settings.tts_provider.strip().lower()
    if provider == "edge":
        return EdgeTTSProvider(
            voice=settings.tts_voice,
            max_chars=settings.tts_max_chars,
            timeout=settings.tts_timeout,
            max_attempts=settings.tts_max_attempts,
            retry_wait=settings.tts_retry_wait,
        )
    raise ValueError(f"TTS_PROVIDER desconhecido: {settings.tts_provider!r} (use 'edge')")
