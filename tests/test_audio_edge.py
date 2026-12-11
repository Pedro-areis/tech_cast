"""`EdgeTTSProvider` com um `communicate_factory` falso (sem rede)."""

import asyncio

import pytest

from techcast.audio.edge import EdgeTTSProvider
from techcast.audio.tts import TTSError, TTSProvider


class FakeCommunicate:
    """Imita `edge_tts.Communicate`: `stream()` é um gerador assíncrono de mensagens."""

    def __init__(self, behavior, text):
        self.behavior = behavior
        self.text = text

    async def stream(self):
        if isinstance(self.behavior, Exception):
            raise self.behavior
        yield {"type": "WordBoundary", "offset": 0, "text": "x"}
        for chunk in self.behavior:
            yield {"type": "audio", "data": chunk}


class Factory:
    """Uma resposta por chamada: lista de pedaços de áudio, ou uma exceção."""

    def __init__(self, behaviors):
        self.behaviors = list(behaviors)
        self.calls = []

    def __call__(self, text, voice, *args, **kwargs):
        self.calls.append((text, voice))
        return FakeCommunicate(self.behaviors.pop(0), text)


def make(factory, max_attempts=3) -> EdgeTTSProvider:
    return EdgeTTSProvider(
        voice="pt-BR-ThalitaMultilingualNeural",
        max_chars=3000,
        timeout=5,
        max_attempts=max_attempts,
        retry_wait=0,
        communicate_factory=factory,
    )


def test_class_attributes_and_interface():
    provider = make(Factory([]))
    assert isinstance(provider, TTSProvider)
    assert provider.file_extension == "mp3"
    assert provider.max_chars == 3000


def test_success_concatenates_audio_chunks_and_ignores_other_messages():
    factory = Factory([[b"aaa", b"bbb"]])

    assert make(factory).synthesize("Olá, mundo.") == b"aaabbb"
    assert factory.calls == [("Olá, mundo.", "pt-BR-ThalitaMultilingualNeural")]


def test_retries_after_error_and_then_succeeds():
    factory = Factory([ConnectionError("rede"), TimeoutError(), [b"ok"]])

    assert make(factory).synthesize("texto") == b"ok"
    assert len(factory.calls) == 3


def test_raises_tts_error_after_attempt_limit():
    factory = Factory([ConnectionError("a"), ConnectionError("b"), ConnectionError("c")])

    with pytest.raises(TTSError):
        make(factory, max_attempts=3).synthesize("texto")
    assert len(factory.calls) == 3


def test_single_attempt_does_not_retry():
    factory = Factory([ConnectionError("a"), [b"x"]])

    with pytest.raises(TTSError):
        make(factory, max_attempts=1).synthesize("texto")
    assert len(factory.calls) == 1


def test_empty_audio_counts_as_failure():
    factory = Factory([[], [], []])

    with pytest.raises(TTSError):
        make(factory).synthesize("texto")


def test_emojis_and_special_characters_are_passed_through():
    factory = Factory([[b"a"]])
    make(factory).synthesize("Olá 🚀 — “aspas” & cia.")
    assert factory.calls[0][0] == "Olá 🚀 — “aspas” & cia."


def test_timeout_gives_useful_message(monkeypatch):
    class Slow:
        async def stream(self):
            await asyncio.sleep(1)
            yield {"type": "audio", "data": b"x"}

    provider = EdgeTTSProvider(
        voice="v", max_chars=10, timeout=0.05, max_attempts=2, retry_wait=0,
        communicate_factory=lambda text, voice: Slow(),
    )  # fmt: skip
    with pytest.raises(TTSError, match="0.05 s"):
        provider.synthesize("oi")


def test_wait_doubles_between_attempts(monkeypatch):
    sleeps = []
    monkeypatch.setattr("techcast.audio.edge.time.sleep", sleeps.append)
    factory = Factory([RuntimeError("a"), RuntimeError("b"), RuntimeError("c")])
    provider = EdgeTTSProvider(
        voice="v", max_chars=10, timeout=5, max_attempts=3, retry_wait=2,
        communicate_factory=factory,
    )  # fmt: skip
    with pytest.raises(TTSError):
        provider.synthesize("oi")
    assert sleeps == [2, 4]


def test_running_event_loop_fails_immediately_without_retries(monkeypatch):
    sleeps = []
    monkeypatch.setattr("techcast.audio.edge.time.sleep", sleeps.append)
    factory = Factory([[b"x"]])
    provider = make(factory)

    async def inside_loop():
        provider.synthesize("oi")

    with pytest.raises(TTSError, match="laço de eventos"):
        asyncio.run(inside_loop())
    assert sleeps == [] and factory.calls == []
