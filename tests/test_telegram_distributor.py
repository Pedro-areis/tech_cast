"""`TelegramDistributor` e `build_caption` (`distribution/telegram.py`). Sem rede: MockTransport."""

import logging

import httpx
import pytest
from pydantic import SecretStr

from techcast.distribution.base import EpisodeToSend, Recipient, SourceRef
from techcast.users.models import UserChannel
from tests.lazy import lazy
from tests.telegram_helpers import CHAT_ID, TOKEN, method_of, multipart_fields

telegram = lazy("techcast.distribution.telegram")
from datetime import UTC, datetime  # noqa: E402


def make_sources(n: int, title_len: int = 60) -> list[SourceRef]:
    return [
        SourceRef(
            title=f"Notícia {i:03d} " + "x" * title_len,
            url=f"https://example.com/{i}",
            source_name=f"Veículo{i:03d}",
            published_at=datetime(2026, 12, 1, tzinfo=UTC),
        )
        for i in range(n)
    ]


def make_episode(sources=None, title="Episódio da semana", audio=b"MP3-BYTES") -> EpisodeToSend:
    return EpisodeToSend(
        episode_id=7,
        title=title,
        audio=audio,
        audio_filename="techcast-2026-W49.mp3",
        sources=make_sources(2) if sources is None else sources,
    )


RECIPIENT = Recipient(user_id=1, address=CHAT_ID)


def distributor(handler):
    return telegram.TelegramDistributor(SecretStr(TOKEN), transport=httpx.MockTransport(handler))


def ok(_request):
    return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})


# --- sendAudio ---------------------------------------------------------------------------


def test_channel_is_telegram():
    assert telegram.TelegramDistributor.channel is UserChannel.TELEGRAM


def test_send_audio_request_is_built_correctly():
    seen = []

    def handler(request):
        seen.append(request)
        return ok(request)

    episode = make_episode()
    distributor(handler).deliver(episode, RECIPIENT)

    assert len(seen) == 1
    request = seen[0]
    assert request.method == "POST"
    assert method_of(request) == "sendAudio"
    fields = multipart_fields(request)
    assert fields["chat_id"][1].decode() == CHAT_ID
    filename, content = fields["audio"]
    assert content == b"MP3-BYTES"
    assert filename == "techcast-2026-W49.mp3"
    assert fields["caption"][1].decode() == telegram.build_caption(episode)
    assert fields["title"][1].decode() == "Episódio da semana"
    assert fields["performer"][1].decode() == "TechCast"


def test_403_becomes_telegram_error_with_description():
    def handler(_request):
        return httpx.Response(
            403,
            json={
                "ok": False,
                "error_code": 403,
                "description": "Forbidden: bot was blocked by the user",
            },
        )

    with pytest.raises(telegram.TelegramError) as info:
        distributor(handler).deliver(make_episode(), RECIPIENT)

    assert "bot was blocked by the user" in str(info.value)


def test_ok_false_with_http_200_is_an_error():
    def handler(_request):
        return httpx.Response(200, json={"ok": False, "description": "Bad Request: chat not found"})

    with pytest.raises(telegram.TelegramError, match="chat not found"):
        distributor(handler).deliver(make_episode(), RECIPIENT)


def test_http_error_without_json_body_is_an_error():
    with pytest.raises(telegram.TelegramError):
        distributor(lambda _r: httpx.Response(502, text="Bad Gateway")).deliver(
            make_episode(), RECIPIENT
        )


def test_telegram_error_is_an_exception():
    assert issubclass(telegram.TelegramError, Exception)


def test_token_and_chat_id_stay_out_of_error_and_logs(caplog):
    caplog.set_level(logging.DEBUG)

    def handler(_request):
        return httpx.Response(
            403, json={"ok": False, "error_code": 403, "description": "Forbidden: blocked"}
        )

    with pytest.raises(telegram.TelegramError) as info:
        distributor(handler).deliver(make_episode(), RECIPIENT)

    texts = [str(info.value), repr(info.value), *(r.getMessage() for r in caplog.records)]
    for text in texts:
        assert TOKEN not in text
        assert CHAT_ID not in text


def test_token_leaking_network_error_is_sanitized(caplog):
    """O erro do httpx cita a URL (que contém o token): a exceção do distribuidor não pode."""
    caplog.set_level(logging.DEBUG)

    def handler(request):
        raise httpx.ConnectError(f"falha ao conectar em {request.url} chat {CHAT_ID}")

    with pytest.raises(Exception) as info:  # noqa: PT011  (TelegramError ou erro de rede limpo)
        distributor(handler).deliver(make_episode(), RECIPIENT)

    texts = [str(info.value), repr(info.value), *(r.getMessage() for r in caplog.records)]
    for text in texts:
        assert TOKEN not in text
        assert CHAT_ID not in text


def test_defaults_do_not_need_a_transport():
    d = telegram.TelegramDistributor(SecretStr(TOKEN))
    assert d.channel is UserChannel.TELEGRAM


# --- build_caption -----------------------------------------------------------------------


def test_caption_has_title_and_one_line_per_source():
    episode = make_episode(sources=make_sources(2))

    caption = telegram.build_caption(episode)

    lines = caption.splitlines()
    assert lines[0] == "Episódio da semana"
    assert "Fontes:" in lines
    assert f"• Veículo000: {episode.sources[0].title}" in lines
    assert f"• Veículo001: {episode.sources[1].title}" in lines
    assert "mais" not in caption  # nada foi cortado
    assert len(caption) <= 1024


def test_caption_never_exceeds_the_limit_and_ends_with_remaining_count():
    episode = make_episode(sources=make_sources(40))

    caption = telegram.build_caption(episode)

    assert len(caption) <= 1024
    kept = [line for line in caption.splitlines() if line.startswith("• ")]
    assert 0 < len(kept) < 40
    last = caption.splitlines()[-1]
    assert last == f"… e mais {40 - len(kept)} fontes"
    # corta em linhas inteiras: toda linha mantida é uma fonte completa
    for line, source in zip(kept, episode.sources, strict=False):
        assert line == f"• {source.source_name}: {source.title}"


@pytest.mark.parametrize("limit", [200, 300, 500, 1024])
def test_caption_respects_custom_limit(limit):
    caption = telegram.build_caption(make_episode(sources=make_sources(40)), limit=limit)

    assert len(caption) <= limit
    assert caption.splitlines()[-1].startswith("… e mais ")


def test_caption_counts_characters_not_bytes():
    sources = [
        SourceRef(
            title="ação ç ã é " * 6,
            url="https://example.com/a",
            source_name="Veículo",
            published_at=datetime(2026, 12, 1, tzinfo=UTC),
        )
    ] * 30
    caption = telegram.build_caption(make_episode(sources=sources))

    assert len(caption) <= 1024
