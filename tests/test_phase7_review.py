"""Correções da revisão da Fase 7: HEAD, XML válido, offset do poller, chat já vinculado."""

import copy
import logging
import xml.etree.ElementTree as ET

import httpx
import pytest
from pydantic import SecretStr

from techcast.distribution import telegram, telegram_link
from techcast.distribution.base import EpisodeToSend, Recipient
from tests.telegram_helpers import CHAT_ID, TOKEN, FakeTelegram, update
from tests.test_telegram_link import get_user, make_user, poller
from tests.test_web_feed import MP3, SCRIPT, add_episode, make_client, storage  # noqa: F401


def test_head_audio_has_length_and_no_body(make_client, storage):  # noqa: F811
    storage.save("a.mp3", MP3)
    response = make_client().head("/audio/a.mp3")
    assert response.status_code == 200
    assert response.headers["content-length"] == str(len(MP3))
    assert response.content == b""


def test_head_feed_has_length_and_no_body(make_client, session_factory, storage):  # noqa: F811
    add_episode(session_factory, storage, 1)
    client = make_client()
    full = client.get("/feed.xml")
    head = client.head("/feed.xml")
    assert head.status_code == 200
    assert head.headers["content-type"].startswith("application/rss+xml")
    assert head.headers["content-length"] == str(len(full.content))
    assert head.content == b""


def test_control_characters_do_not_break_the_feed(make_client, session_factory, storage):  # noqa: F811
    script = copy.deepcopy(SCRIPT)
    script["title"] = "Título\x0b com\x00 controle"
    add_episode(session_factory, storage, 1, script=script)
    response = make_client().get("/feed.xml")
    item = ET.fromstring(response.content).find("channel/item")
    assert item.findtext("title") == "Título com controle"


def test_audio_refuses_tmp_files(make_client, storage, tmp_path):  # noqa: F811
    (tmp_path / "audio" / "techcast-x.mp3.tmp").write_bytes(b"parcial")
    assert make_client().get("/audio/techcast-x.mp3.tmp").status_code == 404


def test_offset_does_not_advance_when_the_database_fails(session_factory, caplog):
    make_user(session_factory)
    fake = FakeTelegram([update(10, "/start tok-1")])
    p = poller(session_factory, fake)
    caplog.set_level(logging.DEBUG)

    def broken():
        raise RuntimeError("database is locked")

    real_factory = p._session_factory
    p._session_factory = broken
    assert p.poll() == 0
    assert any(r.levelno == logging.WARNING for r in caplog.records)
    for record in caplog.records:
        assert CHAT_ID not in record.getMessage() and TOKEN not in record.getMessage()

    p._session_factory = real_factory
    assert p.poll() == 1  # o mesmo update foi entregue de novo
    assert get_user(session_factory, 1).channel_address == CHAT_ID


def test_already_linked_chat_gets_a_specific_reply(session_factory):
    make_user(session_factory)
    fake = FakeTelegram([update(10, "/start tok-1")])
    p = poller(session_factory, fake)
    p.poll()
    fake.updates.append(update(11, "/start tok-1"))  # reentrega do token já usado

    assert p.poll() == 0

    texts = [m["text"] for m in fake.messages()]
    assert texts[0].startswith("Pronto!")
    assert "já está cadastrado" in texts[1]


def test_2xx_without_json_is_an_error():
    d = telegram.TelegramDistributor(
        SecretStr(TOKEN), transport=httpx.MockTransport(lambda _r: httpx.Response(200, text="ok"))
    )
    episode = EpisodeToSend(episode_id=1, title="t", audio=b"x", audio_filename="a.mp3")
    with pytest.raises(telegram.TelegramError):
        d.deliver(episode, Recipient(user_id=1, address=CHAT_ID))


def test_link_module_exports():
    assert telegram_link.ALREADY_LINKED_TEXT
