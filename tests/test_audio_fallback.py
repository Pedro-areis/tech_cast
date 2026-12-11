"""`FallbackTTSProvider`: o reserva assume quando o primário levanta `TTSError`."""

import logging

import pytest

from techcast.audio.fallback import FallbackTTSProvider
from techcast.audio.tts import TTSError, TTSProvider
from tests.fakes import FakeTTSProvider


def test_uses_primary_when_it_works():
    primary, backup = FakeTTSProvider(), FakeTTSProvider()

    result = FallbackTTSProvider(primary, backup).synthesize("oi")

    assert result == b"<audio:oi>"
    assert primary.calls == ["oi"]
    assert backup.calls == []


def test_uses_backup_on_tts_error_and_logs_warning(caplog):
    primary = FakeTTSProvider(fail_with=TTSError("fora do ar"))
    backup = FakeTTSProvider()
    provider = FallbackTTSProvider(primary, backup)

    with caplog.at_level(logging.WARNING):
        assert provider.synthesize("oi") == b"<audio:oi>"

    assert backup.calls == ["oi"]
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert warnings
    assert any(getattr(r, "stage", None) == "synthesizing" for r in warnings)


def test_tts_error_from_backup_propagates():
    provider = FallbackTTSProvider(
        FakeTTSProvider(fail_with=TTSError("a")), FakeTTSProvider(fail_with=TTSError("b"))
    )
    with pytest.raises(TTSError):
        provider.synthesize("oi")


def test_other_exceptions_do_not_trigger_fallback():
    backup = FakeTTSProvider()
    provider = FallbackTTSProvider(FakeTTSProvider(fail_with=RuntimeError("bug")), backup)

    with pytest.raises(RuntimeError):
        provider.synthesize("oi")
    assert backup.calls == []


def test_max_chars_is_the_minimum_and_extension_comes_from_the_primary():
    provider = FallbackTTSProvider(FakeTTSProvider(max_chars=3000), FakeTTSProvider(max_chars=500))
    assert isinstance(provider, TTSProvider)
    assert provider.max_chars == 500
    assert provider.file_extension == "mp3"


def test_different_file_extensions_are_refused():
    backup = FakeTTSProvider()
    backup.file_extension = "wav"
    with pytest.raises(ValueError, match="file_extension"):
        FallbackTTSProvider(FakeTTSProvider(), backup)
