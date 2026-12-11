"""Fase 8, volta 1 da revisão: URLs seguras, episódio manual duplo, MP3 ausente, limite de
login, Origin, validação de senha e rotas que faltavam nos testes."""

import logging
from datetime import UTC, datetime

import httpx
import pytest

from techcast.config import Settings
from techcast.episodes.locks import EpisodeBusyError
from techcast.episodes.models import Episode, EpisodeStatus
from techcast.news.models import NewsItem
from techcast.news.rss import FeedConfig, RssNewsSource
from techcast.web.templating import safe_url
from tests.test_web_admin import (  # noqa: F401  (fixtures)
    PASSWORD,
    add_failed_researching,
    add_full_episode,
    admin,
    client,
    make_client,
    world,
)


@pytest.mark.parametrize(
    "url", ["javascript:alert(1)", "JaVaScRiPt:alert(1)", "data:text/html,<b>x</b>", "", None]
)
def test_safe_url_blocks_non_http(url):
    assert safe_url(url) == "#"


def test_safe_url_keeps_http():
    assert safe_url("https://example.com/a?b=1") == "https://example.com/a?b=1"


@pytest.mark.parametrize("bad", ["javascript:alert(1)", "data:text/html,x"])
def test_pages_never_render_unsafe_href(client, admin, session_factory, tmp_path, bad):  # noqa: F811
    (tmp_path / "audio").mkdir(exist_ok=True)
    (tmp_path / "audio" / "techcast-2026-W41.mp3").write_bytes(b"mp3")
    episode_id = add_full_episode(session_factory, 1)
    with session_factory() as session:
        session.query(NewsItem).update({"url": bad})
        session.commit()
    assert f'href="{bad}"' not in client.get("/episodios").text
    assert 'href="#"' in client.get("/episodios").text
    assert f'href="{bad}"' not in admin.get(f"/admin/episodios/{episode_id}").text


def test_rss_drops_non_http_links():
    xml = """<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>
    <item><title>Ruim</title><link>javascript:alert(1)</link>
    <pubDate>Mon, 30 Nov 2026 10:00:00 GMT</pubDate></item>
    <item><title>Bom</title><link>https://example.com/ok</link>
    <pubDate>Mon, 30 Nov 2026 10:00:00 GMT</pubDate></item></channel></rss>"""
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text=xml))
    source = RssNewsSource(
        [FeedConfig(name="F", url="https://feed.example/rss", lang="pt")], transport=transport
    )
    items = source.fetch(datetime(2026, 11, 1, tzinfo=UTC), datetime(2026, 12, 31, tzinfo=UTC))
    assert [i.url for i in items] == ["https://example.com/ok"]


def test_manual_episode_double_click_creates_only_one(admin, session_factory):  # noqa: F811
    with session_factory() as session:
        session.add(
            Episode(
                period_start=datetime(2026, 1, 1, tzinfo=UTC),
                period_end=datetime(2026, 1, 8, tzinfo=UTC),
                status=EpisodeStatus.SCRIPTING,
            )
        )
        session.commit()

    response = admin.post("/admin/episodios", follow_redirects=False)

    assert response.status_code == 409
    assert "já há um episódio em execução" in response.text.lower()
    with session_factory() as session:
        assert session.query(Episode).count() == 1


def test_episodes_page_omits_episode_without_mp3(client, session_factory):  # noqa: F811
    add_full_episode(session_factory, 1, title="Sem arquivo")
    with session_factory() as session:
        session.query(Episode).update({"audio_path": "/home/pedro/x/techcast.mp3"})
        session.commit()
    text = client.get("/episodios").text
    assert "<audio" not in text and "/home/pedro" not in text


def test_login_is_limited_after_five_failures(client):  # noqa: F811
    for _ in range(5):
        assert client.post("/admin/login", data={"password": "errada"}).status_code == 401
    response = client.post("/admin/login", data={"password": PASSWORD})
    assert response.status_code == 429
    assert "muitas tentativas" in response.text.lower()
    assert client.get("/admin", follow_redirects=False).status_code == 303


def test_login_limit_expires(client):  # noqa: F811
    limiter = client.app.state.login_limiter
    limiter.window = 1.0
    for _ in range(5):
        client.post("/admin/login", data={"password": "errada"})
    assert limiter.blocked()
    import time as _t

    _t.sleep(1.1)
    assert client.post("/admin/login", data={"password": PASSWORD}, follow_redirects=False)


@pytest.mark.parametrize("overrides", [{"admin_password": "curta"}, {"session_secret": "y" * 31}])
def test_settings_reject_weak_secrets(overrides):
    with pytest.raises(ValueError):
        Settings(_env_file=None, **overrides)


def test_settings_accept_minimum_sizes():
    Settings(_env_file=None, admin_password="a" * 12, session_secret="b" * 32)


def test_cross_origin_post_is_forbidden(admin, session_factory):  # noqa: F811
    response = admin.post(
        "/admin/episodios", headers={"Origin": "https://evil.example"}, follow_redirects=False
    )
    assert response.status_code == 403
    with session_factory() as session:
        assert session.query(Episode).count() == 0


def test_cross_origin_referer_is_forbidden_when_no_origin(admin):  # noqa: F811
    response = admin.post(
        "/admin/episodios",
        headers={"Referer": "https://evil.example/pagina"},
        follow_redirects=False,
    )
    assert response.status_code == 403


def test_same_origin_post_is_allowed(admin):  # noqa: F811
    response = admin.post(
        "/admin/episodios", headers={"Origin": "http://testserver"}, follow_redirects=False
    )
    assert response.status_code == 303


def test_admin_list_fragment_requires_login(client):  # noqa: F811
    response = client.get("/admin/lista", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/admin/login"


def test_login_page_and_logout_are_503_when_admin_disabled(make_client):  # noqa: F811
    c = make_client(admin_password="")
    assert c.get("/admin/login").status_code == 503
    assert c.post("/admin/logout").status_code == 503
    assert c.get("/admin/lista").status_code == 503


def test_signup_without_bot_username_is_503_and_creates_nothing(make_client, session_factory):  # noqa: F811
    from techcast.users.models import User

    c = make_client(telegram_bot_username="")
    response = c.post("/signup", data={"name": "Ana", "email": "ana@example.com"})
    assert response.status_code == 503
    with session_factory() as session:
        assert session.query(User).count() == 0


def test_background_busy_logs_warning_with_episode_id(caplog):
    from techcast.web.routes import admin as admin_routes

    def busy(*_a, **_k):
        raise EpisodeBusyError("ocupado")

    original = admin_routes.retry_and_run_episode
    admin_routes.retry_and_run_episode = busy
    try:
        with caplog.at_level(logging.WARNING):
            admin_routes._retry_in_background(None, 7, None, None)
    finally:
        admin_routes.retry_and_run_episode = original
    record = next(r for r in caplog.records if r.levelno == logging.WARNING)
    assert record.episode_id == 7
