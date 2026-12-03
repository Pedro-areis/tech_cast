"""Contratos dos provedores (ADR 0005): as ABCs, os fakes e o `FallbackLLMProvider`."""

import logging
from datetime import UTC, datetime

import pytest

from techcast.audio.storage import AudioStorage
from techcast.audio.tts import TTSProvider
from techcast.content.llm import FallbackLLMProvider, LLMProvider
from techcast.distribution.base import Distributor, EpisodeToSend, Recipient
from techcast.news.sources import CollectedNews, NewsSource
from tests.fakes import (
    FakeDistributor,
    FakeLLMProvider,
    FakeNewsSource,
    FakeTTSProvider,
    InMemoryAudioStorage,
)


@pytest.mark.parametrize(
    "interface", [NewsSource, LLMProvider, TTSProvider, AudioStorage, Distributor]
)
def test_interfaces_cannot_be_instantiated(interface):
    with pytest.raises(TypeError, match="abstract"):
        interface()


def test_incomplete_implementation_is_rejected_on_instantiation():
    # É a vantagem da ABC sobre o Protocol: o erro aparece ao criar o objeto, sem
    # precisar de um verificador de tipos.
    class StorageWithoutLoad(AudioStorage):
        def save(self, key: str, data: bytes) -> str:
            return key

        def exists(self, key: str) -> bool:
            return False

    with pytest.raises(TypeError, match="load"):
        StorageWithoutLoad()


def news(day: int) -> CollectedNews:
    return CollectedNews(
        title=f"Notícia {day}",
        url=f"https://example.com/{day}",
        source_name="Exemplo",
        published_at=datetime(2026, 11, day, tzinfo=UTC),
        summary="",
    )


def test_fake_news_source_filters_by_period():
    source = FakeNewsSource([news(8), news(9), news(15), news(16)])
    start, end = datetime(2026, 11, 9, tzinfo=UTC), datetime(2026, 11, 16, tzinfo=UTC)

    # Intervalo semiaberto [start, end): o dia 16 é da semana seguinte.
    assert [n.url for n in source.fetch(start, end)] == [
        "https://example.com/9",
        "https://example.com/15",
    ]
    assert source.calls == [(start, end)]


def test_fake_llm_returns_responses_in_order_and_raises_scripted_errors():
    llm = FakeLLMProvider(["{inválido", TimeoutError("503"), '{"ok": true}'])

    assert llm.complete("p1").text == "{inválido"
    with pytest.raises(TimeoutError):
        llm.complete("p2")
    assert llm.complete("p3", json_schema={"type": "object"}).text == '{"ok": true}'
    assert llm.calls[-1] == ("p3", {"type": "object"})
    with pytest.raises(AssertionError, match="mais vezes"):
        llm.complete("p4")


def test_fallback_uses_primary_when_it_works():
    primary = FakeLLMProvider(["principal"], model="primary")
    fallback = FakeLLMProvider([], model="fallback")

    response = FallbackLLMProvider(primary, fallback).complete("p")

    assert response.model == "primary"
    assert fallback.calls == []


def test_fallback_uses_reserve_when_primary_fails(caplog):
    primary = FakeLLMProvider([ConnectionError("503 com chave=segredo")], model="primary")
    fallback = FakeLLMProvider(["reserva"], model="fallback")
    schema = {"type": "object"}

    with caplog.at_level(logging.WARNING):
        response = FallbackLLMProvider(primary, fallback).complete("p", json_schema=schema)

    assert (response.model, response.text) == ("fallback", "reserva")
    assert fallback.calls == [("p", schema)]
    # O log diz que trocou de provedor, mas não copia a mensagem do erro.
    assert caplog.records[0].error_type == "ConnectionError"
    assert "segredo" not in caplog.text


def test_fallback_propagates_when_both_fail():
    llm = FallbackLLMProvider(
        FakeLLMProvider([ConnectionError("principal")]),
        FakeLLMProvider([ConnectionError("reserva")]),
    )
    with pytest.raises(ConnectionError, match="reserva"):
        llm.complete("p")


def test_fake_tts_enforces_max_chars_and_can_fail():
    tts = FakeTTSProvider(max_chars=10)
    assert tts.synthesize("olá") == "<audio:olá>".encode()
    with pytest.raises(ValueError, match="limite 10"):
        tts.synthesize("x" * 11)

    with pytest.raises(RuntimeError):
        FakeTTSProvider(fail_with=RuntimeError("tts fora")).synthesize("olá")


def test_in_memory_storage_saves_overwrites_and_loads():
    storage = InMemoryAudioStorage()
    assert not storage.exists("ep.mp3")
    with pytest.raises(FileNotFoundError):
        storage.load("ep.mp3")

    storage.save("ep.mp3", b"v1")
    storage.save("ep.mp3", b"v2")  # reprocessamento grava por cima

    assert storage.exists("ep.mp3")
    assert storage.load("ep.mp3") == b"v2"


def test_fake_distributor_records_deliveries_and_fails_per_user():
    distributor = FakeDistributor(fail_for={2})
    episode = EpisodeToSend(episode_id=1, title="Ep 1", audio=b"", audio_filename="ep.mp3")

    distributor.deliver(episode, Recipient(user_id=1, address="111"))
    with pytest.raises(ConnectionError):
        distributor.deliver(episode, Recipient(user_id=2, address="222"))

    assert [(ep, r.user_id) for ep, r in distributor.sent] == [(1, 1)]


def test_recipient_repr_hides_address():
    # O chat ID é dado pessoal: não pode vazar num log de erro que imprima o objeto.
    assert "98765" not in repr(Recipient(user_id=1, address="98765"))
