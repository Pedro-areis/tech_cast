"""`build_tts_provider` e as variáveis de ambiente de áudio em `Settings`."""

import pytest

from techcast.audio.edge import EdgeTTSProvider
from techcast.audio.factory import build_tts_provider
from techcast.config import Settings


def test_audio_settings_defaults():
    s = Settings(_env_file=None)
    assert s.tts_provider == "edge"
    assert s.tts_voice == "pt-BR-ThalitaMultilingualNeural"
    assert s.tts_max_chars == 3000
    assert s.tts_timeout == 60
    assert s.tts_max_attempts == 3
    assert s.tts_retry_wait == 5
    assert s.audio_bitrate_kbps == 64
    assert s.audio_sample_rate == 24000
    assert s.audio_soft_limit_mb == 10
    assert s.audio_hard_limit_mb == 50
    assert s.ffmpeg_bin == "ffmpeg"


def test_audio_settings_read_environment(monkeypatch):
    monkeypatch.setenv("TTS_VOICE", "pt-BR-AntonioNeural")
    monkeypatch.setenv("TTS_MAX_CHARS", "1500")
    monkeypatch.setenv("AUDIO_BITRATE_KBPS", "96")
    monkeypatch.setenv("AUDIO_SAMPLE_RATE", "44100")
    monkeypatch.setenv("FFMPEG_BIN", "/opt/ffmpeg")
    s = Settings(_env_file=None)
    assert s.tts_voice == "pt-BR-AntonioNeural"
    assert s.tts_max_chars == 1500
    assert s.audio_bitrate_kbps == 96
    assert s.audio_sample_rate == 44100
    assert s.ffmpeg_bin == "/opt/ffmpeg"


def test_factory_builds_edge_provider_from_settings():
    provider = build_tts_provider(Settings(_env_file=None, tts_max_chars=1200))
    assert isinstance(provider, EdgeTTSProvider)
    assert provider.max_chars == 1200
    assert provider.file_extension == "mp3"


def test_factory_rejects_unknown_provider():
    with pytest.raises(ValueError):
        build_tts_provider(Settings(_env_file=None, tts_provider="piper"))
