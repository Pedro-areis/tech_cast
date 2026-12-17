"""`TelegramLinkPoller` (`distribution/telegram_link.py`): vínculo por `/start <token>`."""

import logging

import httpx
from pydantic import SecretStr
from sqlalchemy import select

from techcast.users.models import User
from tests.lazy import lazy
from tests.telegram_helpers import CHAT_ID, TOKEN, FakeTelegram, update

link = lazy("techcast.distribution.telegram_link")


def make_user(session_factory, n=1, **kwargs) -> int:
    with session_factory() as session:
        user = User(
            name=f"Usuário {n}", email=f"user{n}@example.com", link_token=f"tok-{n}", **kwargs
        )
        session.add(user)
        session.commit()
        return user.id


def get_user(session_factory, user_id) -> User:
    with session_factory() as session:
        return session.get(User, user_id)


def poller(session_factory, fake: FakeTelegram):
    return link.TelegramLinkPoller(SecretStr(TOKEN), session_factory, transport=fake.transport)


def test_valid_token_links_chat_clears_token_and_replies(session_factory):
    user_id = make_user(session_factory)
    fake = FakeTelegram([update(10, "/start tok-1")])

    linked = poller(session_factory, fake).poll()

    assert linked == 1
    user = get_user(session_factory, user_id)
    assert user.channel_address == CHAT_ID
    assert user.link_token is None
    [message] = fake.messages()
    assert str(message["chat_id"]) == CHAT_ID
    assert message["text"].startswith("Pronto!")


def test_unknown_token_does_not_link_and_replies_help(session_factory):
    user_id = make_user(session_factory)
    fake = FakeTelegram([update(10, "/start nao-existe")])

    linked = poller(session_factory, fake).poll()

    assert linked == 0
    user = get_user(session_factory, user_id)
    assert user.channel_address is None
    assert user.link_token == "tok-1"
    [message] = fake.messages()
    assert str(message["chat_id"]) == CHAT_ID
    assert message["text"] and not message["text"].startswith("Pronto!")


def test_start_without_token_replies_help_without_linking(session_factory):
    user_id = make_user(session_factory)
    fake = FakeTelegram([update(10, "/start")])

    assert poller(session_factory, fake).poll() == 0

    assert get_user(session_factory, user_id).channel_address is None
    [message] = fake.messages()
    assert not message["text"].startswith("Pronto!")


def test_used_token_cannot_link_a_second_chat(session_factory):
    user_id = make_user(session_factory)
    fake = FakeTelegram([update(10, "/start tok-1", "111"), update(11, "/start tok-1", "222")])

    linked = poller(session_factory, fake).poll()

    assert linked == 1
    assert get_user(session_factory, user_id).channel_address == "111"
    texts = [(str(m["chat_id"]), m["text"]) for m in fake.messages()]
    assert texts[0][0] == "111" and texts[0][1].startswith("Pronto!")
    assert texts[1][0] == "222" and not texts[1][1].startswith("Pronto!")


def test_two_users_linked_in_one_poll(session_factory):
    a, b = make_user(session_factory, 1), make_user(session_factory, 2)
    fake = FakeTelegram([update(10, "/start tok-1", "111"), update(11, "/start tok-2", "222")])

    assert poller(session_factory, fake).poll() == 2

    assert get_user(session_factory, a).channel_address == "111"
    assert get_user(session_factory, b).channel_address == "222"


def test_offset_advances_and_updates_are_not_reprocessed(session_factory):
    make_user(session_factory)
    fake = FakeTelegram([update(10, "/start tok-1"), update(11, "oi")])
    p = poller(session_factory, fake)

    first = p.poll()
    second = p.poll()

    assert first == 1 and second == 0
    get_updates = [params for method, params in fake.calls if method == "getUpdates"]
    assert int(get_updates[1]["offset"]) == 12  # último update_id + 1
    assert int(get_updates[1].get("timeout", 0)) == 0
    assert len(fake.messages()) == 2  # um por update da primeira rodada, nenhum na segunda


def test_updates_without_a_text_message_are_ignored(session_factory):
    make_user(session_factory)
    fake = FakeTelegram([{"update_id": 5, "edited_message": {"chat": {"id": 1}, "text": "x"}}])

    assert poller(session_factory, fake).poll() == 0
    assert fake.messages() == []


def test_network_error_returns_zero_and_logs_warning_without_secrets(session_factory, caplog):
    make_user(session_factory)
    caplog.set_level(logging.DEBUG)

    def handler(request):
        raise httpx.ConnectError(f"sem rede para {request.url}")

    p = link.TelegramLinkPoller(
        SecretStr(TOKEN), session_factory, transport=httpx.MockTransport(handler)
    )

    assert p.poll() == 0
    assert any(r.levelno == logging.WARNING for r in caplog.records)
    for record in caplog.records:
        assert TOKEN not in record.getMessage()


def test_logs_do_not_contain_chat_id_or_token(session_factory, caplog):
    make_user(session_factory)
    caplog.set_level(logging.DEBUG)
    fake = FakeTelegram([update(10, "/start tok-1"), update(11, "/start nada")])

    poller(session_factory, fake).poll()

    for record in caplog.records:
        text = record.getMessage() + str(getattr(record, "__dict__", {}))
        assert CHAT_ID not in text
        assert TOKEN not in text


def test_users_table_unchanged_for_unrelated_users(session_factory):
    other = make_user(session_factory, 2)
    fake = FakeTelegram([update(10, "/start tok-1")])  # tok-1 não existe

    poller(session_factory, fake).poll()

    with session_factory() as session:
        assert session.scalars(select(User.channel_address)).all() == [None]
    assert get_user(session_factory, other).link_token == "tok-2"
