"""Fase 8: interface web (cadastro, histórico público, login e área do admin).

Pontos de injeção (contrato que o implementador deve criar):
- `techcast.web.app.create_app(settings: Settings) -> FastAPI`: monta a app com o
  `SessionMiddleware` já configurado a partir das `settings` recebidas (o middleware é
  fixado na construção, então `dependency_overrides` não basta para ele). O módulo
  continua expondo `app = create_app(get_settings())` para o uvicorn; esse `app` não pode
  falhar na importação com `ADMIN_PASSWORD`/`SESSION_SECRET` vazios.
- `techcast.web.deps.get_pipeline_deps() -> PipelineDeps`: dependência dos provedores que
  as rotas passam ao pipeline em `BackgroundTasks`.
- `techcast.web.deps.get_session_factory() -> sessionmaker`: idem, a fábrica de sessões
  usada pelo pipeline em segundo plano (o pipeline abre as próprias sessões).
- `techcast.db.session.get_session` e `techcast.config.get_settings`: como na Fase 7.
- `locks_dir` vem de `settings.locks_dir`.
O `TestClient` executa as `BackgroundTasks` antes de devolver a resposta, então ao fim de
um `client.post(...)` o pipeline (com fakes) já rodou.
"""

import logging
import time
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from techcast.config import Settings, get_settings
from techcast.db.session import get_session
from techcast.episodes.locks import episode_lock
from techcast.episodes.models import (
    Delivery,
    DeliveryStatus,
    Episode,
    EpisodeNewsItem,
    EpisodeStage,
    EpisodeStatus,
    Story,
)
from techcast.news.models import NewsItem
from techcast.users.models import User
from tests.lazy import lazy
from tests.pipeline_world import add_episode, build_world, load_episode, patch_assembler
from tests.test_audio_stage import SCRIPT

web_app = lazy("techcast.web.app")
web_deps = lazy("techcast.web.deps")

PASSWORD = "senha-do-admin"
BOT = "techcast_bot"
EMAIL = "maria.secreta@example.com"
CHAT_ID = "777123456"


def make_settings(tmp_path, **overrides) -> Settings:
    defaults = {
        "admin_password": PASSWORD,
        "session_secret": "x" * 40,
        "session_https_only": False,
        "telegram_bot_username": BOT,
        "locks_dir": str(tmp_path / "locks"),
        "audio_dir": str(tmp_path / "audio"),
    }
    return Settings(_env_file=None, **{**defaults, **overrides})


@pytest.fixture
def world(tmp_path, monkeypatch):
    patch_assembler(monkeypatch)
    return build_world(tmp_path, first_day=datetime.now(UTC) - timedelta(days=6))


@pytest.fixture
def make_client(tmp_path, session_factory, world):
    def build(**setting_overrides) -> TestClient:
        settings = make_settings(tmp_path, **setting_overrides)
        app = web_app.create_app(settings)

        def override_session():
            with session_factory() as session:
                yield session

        app.dependency_overrides[get_session] = override_session
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[web_deps.get_pipeline_deps] = lambda: world.deps
        app.dependency_overrides[web_deps.get_session_factory] = lambda: session_factory
        return TestClient(app)

    return build


@pytest.fixture
def client(make_client) -> TestClient:
    return make_client()


@pytest.fixture
def admin(make_client) -> TestClient:
    c = make_client()
    response = c.post("/admin/login", data={"password": PASSWORD}, follow_redirects=False)
    assert response.status_code == 303
    return c


def add_user(session_factory, name="Maria", email=EMAIL, chat_id=CHAT_ID) -> int:
    with session_factory() as session:
        user = User(name=name, email=email, channel_address=chat_id)
        session.add(user)
        session.commit()
        return user.id


def add_full_episode(
    session_factory,
    n: int,
    status=EpisodeStatus.PUBLISHED,
    title="Título do episódio",
    user_id: int | None = None,
) -> int:
    """Episódio com roteiro, uma pauta, uma notícia usada e (opcional) uma entrega."""
    with session_factory() as session:
        episode = Episode(
            period_key=f"2026-W{40 + n}",
            period_start=datetime(2026, 11, 23, tzinfo=UTC),
            period_end=datetime(2026, 11, 30, tzinfo=UTC),
            status=status,
            failed_stage=EpisodeStage.SYNTHESIZING if status == EpisodeStatus.FAILED else None,
            error_message="erro-visivel-xyz" if status == EpisodeStatus.FAILED else None,
            script={**SCRIPT, "title": title},
            audio_path=f"techcast-2026-W{40 + n}.mp3",
        )
        session.add(episode)
        session.flush()
        story = Story(episode_id=episode.id, position=1, title=f"Pauta {title}")
        item = NewsItem(
            title=f"Notícia {n}",
            url=f"https://example.com/noticia-{n}",
            source_name=f"Veiculo{n}",
            published_at=datetime(2026, 11, 25, 9, 0, tzinfo=UTC),
        )
        session.add_all([story, item])
        session.flush()
        session.add(EpisodeNewsItem(episode_id=episode.id, news_item_id=item.id, story_id=story.id))
        if user_id is not None:
            session.add(
                Delivery(
                    episode_id=episode.id,
                    user_id=user_id,
                    status=DeliveryStatus.FAILED,
                    error_message="bot bloqueado",
                )
            )
        session.commit()
        return episode.id


def add_failed_researching(session_factory) -> int:
    # período alinhado ao `world` (notícias a partir de now - 6 dias): o teste não depende da data
    now = datetime.now(UTC)
    return add_episode(
        session_factory,
        status=EpisodeStatus.FAILED,
        start=now - timedelta(days=7),
        end=now,
        failed_stage=EpisodeStage.RESEARCHING,
        error_message="boom-pesquisa",
    )


# --- cadastro ----------------------------------------------------------------------------


def test_home_has_signup_form(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "/signup" in response.text
    assert 'name="email"' in response.text
    assert 'name="name"' in response.text


def test_signup_returns_bot_link_fragment(client, session_factory):
    response = client.post("/signup", data={"name": "Ana", "email": "Ana@Example.com"})

    assert response.status_code == 200
    assert "<html" not in response.text.lower()  # fragmento HTMX, não a página inteira
    with session_factory() as session:
        user = session.query(User).one()
    assert user.email == "ana@example.com"  # minúsculas
    assert user.channel_address is None
    assert user.name == "Ana"
    assert len(user.link_token) == 32  # secrets.token_urlsafe(24)
    assert f"t.me/{BOT}?start={user.link_token}" in response.text


def test_signup_tokens_are_unique(client, session_factory):
    client.post("/signup", data={"name": "A", "email": "a@example.com"})
    client.post("/signup", data={"name": "B", "email": "b@example.com"})
    with session_factory() as session:
        tokens = {u.link_token for u in session.query(User).all()}
    assert len(tokens) == 2


@pytest.mark.parametrize("email", ["ana@example.com", "ANA@EXAMPLE.COM", "Ana@Example.com"])
def test_signup_duplicate_email_is_422_without_leaking_owner(client, session_factory, email):
    add_user(session_factory, name="Dona Secreta", email="ana@example.com", chat_id="123")

    response = client.post("/signup", data={"name": "Outra", "email": email})

    assert response.status_code == 422
    assert "e-mail já cadastrado" in response.text.lower()
    assert "Dona Secreta" not in response.text
    with session_factory() as session:
        assert session.query(User).count() == 1


@pytest.mark.parametrize(
    "data",
    [
        {"name": "", "email": "a@example.com"},
        {"name": "   ", "email": "a@example.com"},
        {"name": "x" * 121, "email": "a@example.com"},
        {"name": "Ana", "email": ""},
        {"name": "Ana", "email": "isto-nao-e-email"},
        {"name": "Ana", "email": "a" * 250 + "@example.com"},
        {"email": "a@example.com"},
        {"name": "Ana"},
    ],
)
def test_signup_invalid_fields_are_422_and_create_nothing(client, session_factory, data):
    response = client.post("/signup", data=data)

    assert response.status_code == 422
    assert response.text.strip()  # traz uma mensagem
    with session_factory() as session:
        assert session.query(User).count() == 0


def test_signup_name_at_limit_is_accepted(client):
    assert (
        client.post("/signup", data={"name": "x" * 120, "email": "a@example.com"}).status_code
        == 200
    )


# --- histórico público -------------------------------------------------------------------


def test_episodes_lists_only_published_with_audio_and_sources(client, session_factory, tmp_path):
    (tmp_path / "audio").mkdir(exist_ok=True)
    (tmp_path / "audio" / "techcast-2026-W41.mp3").write_bytes(b"mp3")
    add_full_episode(session_factory, 1, title="Episódio publicado")
    add_full_episode(session_factory, 2, status=EpisodeStatus.FAILED, title="Episódio falho")
    add_full_episode(session_factory, 3, status=EpisodeStatus.SCRIPTING, title="Em andamento")

    response = client.get("/episodios")

    assert response.status_code == 200
    text = response.text
    assert "Episódio publicado" in text
    assert "<audio" in text
    assert "/audio/techcast-2026-W41.mp3" in text
    assert "https://example.com/noticia-1" in text
    assert "Veiculo1" in text
    assert "Episódio falho" not in text and "Em andamento" not in text
    assert "techcast-2026-W42.mp3" not in text and "techcast-2026-W43.mp3" not in text
    assert "erro-visivel-xyz" not in text


def test_episodes_empty_history_is_ok(client):
    response = client.get("/episodios")
    assert response.status_code == 200
    assert "<audio" not in response.text


def test_public_pages_have_no_personal_data(client, session_factory):
    user_id = add_user(session_factory)
    add_full_episode(session_factory, 1, user_id=user_id)

    client.post("/signup", data={"name": "Nova", "email": "nova.pessoa@example.com"})
    bodies = [client.get("/").text, client.get("/episodios").text]
    bodies.append(
        client.post("/signup", data={"name": "Nova", "email": "nova.pessoa@example.com"}).text
    )

    for body in bodies:
        for secret in (EMAIL, CHAT_ID, "Maria"):
            assert secret not in body
    assert "nova.pessoa@example.com" not in bodies[0] + bodies[1]


def test_signup_does_not_log_personal_data(client, caplog):
    caplog.set_level(logging.DEBUG)
    client.post("/signup", data={"name": "Pessoa Log", "email": "pessoa.log@example.com"})
    client.post("/signup", data={"name": "Pessoa Log", "email": "pessoa.log@example.com"})
    assert "pessoa.log@example.com" not in caplog.text


# --- login e acesso ----------------------------------------------------------------------

ADMIN_GETS = ["/admin", "/admin/episodios/1"]
ADMIN_POSTS = ["/admin/episodios/1/retry", "/admin/episodios", "/admin/logout"]


@pytest.mark.parametrize("path", ADMIN_GETS)
def test_admin_get_without_login_redirects_to_login(client, path):
    response = client.get(path, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/admin/login"


@pytest.mark.parametrize("path", ["/admin/episodios/1/retry", "/admin/episodios"])
def test_admin_post_without_login_redirects_and_does_nothing(client, session_factory, path):
    response = client.post(path, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/admin/login"
    with session_factory() as session:
        assert session.query(Episode).count() == 0


def test_login_page_is_public(client):
    response = client.get("/admin/login")
    assert response.status_code == 200
    assert 'name="password"' in response.text


def test_wrong_password_does_not_create_session(client):
    response = client.post("/admin/login", data={"password": "errada"}, follow_redirects=False)
    assert response.status_code in (200, 401, 422)
    assert client.get("/admin", follow_redirects=False).status_code == 303


def test_missing_password_field_does_not_create_session(client):
    response = client.post("/admin/login", data={}, follow_redirects=False)
    assert response.status_code in (200, 401, 422)
    assert client.get("/admin", follow_redirects=False).status_code == 303


def test_login_ok_opens_admin(client):
    response = client.post("/admin/login", data={"password": PASSWORD}, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/admin"
    assert client.get("/admin").status_code == 200


def test_session_cookie_is_signed_and_http_only(client):
    response = client.post("/admin/login", data={"password": PASSWORD}, follow_redirects=False)
    cookie = response.headers["set-cookie"].lower()
    assert "session=" in cookie
    assert PASSWORD not in cookie
    assert "httponly" in cookie


def test_forged_cookie_does_not_open_admin(client):
    client.cookies.set("session", "eyJhZG1pbiI6IHRydWV9.forjado.assinatura")
    assert client.get("/admin", follow_redirects=False).status_code == 303


def test_logout_ends_session(admin):
    assert admin.post("/admin/logout", follow_redirects=False).status_code == 303
    assert admin.get("/admin", follow_redirects=False).status_code == 303


def test_session_expires_after_max_age(make_client):
    c = make_client(session_max_age=1)
    c.post("/admin/login", data={"password": PASSWORD})
    assert c.get("/admin").status_code == 200
    time.sleep(2.2)
    response = c.get("/admin", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/admin/login"


@pytest.mark.parametrize("empty", [{"admin_password": ""}, {"session_secret": ""}])
def test_admin_disabled_when_secret_settings_empty(make_client, empty):
    c = make_client(**empty)
    assert c.get("/admin").status_code == 503
    assert c.get("/admin/episodios/1").status_code == 503
    assert c.post("/admin/episodios").status_code == 503
    assert c.post("/admin/episodios/1/retry").status_code == 503
    assert c.post("/admin/login", data={"password": ""}).status_code == 503
    assert c.post("/admin/login", data={"password": PASSWORD}).status_code == 503
    # as rotas públicas seguem no ar
    assert c.get("/").status_code == 200


def test_config_defaults_for_admin():
    s = Settings(_env_file=None)
    assert s.session_max_age == 28800
    assert s.session_https_only is False
    assert s.admin_password.get_secret_value() == ""
    assert s.session_secret.get_secret_value() == ""
    assert PASSWORD not in repr(make_settings_for_repr())


def make_settings_for_repr() -> Settings:
    return Settings(_env_file=None, admin_password=PASSWORD, session_secret="y" * 40)


# --- área do admin -----------------------------------------------------------------------


def test_admin_list_shows_status_stage_and_error(admin, session_factory):
    episode_id = add_full_episode(session_factory, 2, status=EpisodeStatus.FAILED)

    response = admin.get("/admin")

    assert response.status_code == 200
    assert "erro-visivel-xyz" in response.text
    assert "synthesizing" in response.text.lower() or "síntese" in response.text.lower()
    assert f"/admin/episodios/{episode_id}" in response.text


def test_admin_list_polls_only_while_something_runs(admin, session_factory):
    add_full_episode(session_factory, 1)
    add_full_episode(session_factory, 2, status=EpisodeStatus.FAILED)
    assert "every 5s" not in admin.get("/admin").text

    add_full_episode(session_factory, 3, status=EpisodeStatus.SCRIPTING)
    assert "every 5s" in admin.get("/admin").text


def test_admin_detail_shows_script_stories_sources_and_deliveries(admin, session_factory):
    user_id = add_user(session_factory, name="Maria Entrega")
    episode_id = add_full_episode(session_factory, 1, title="Roteiro do admin", user_id=user_id)

    response = admin.get(f"/admin/episodios/{episode_id}")

    assert response.status_code == 200
    text = response.text
    assert "Roteiro do admin" in text
    assert "Pauta Roteiro do admin" in text
    assert "https://example.com/noticia-1" in text
    assert "Veiculo1" in text
    assert "2026" in text  # data de publicação da fonte
    assert "Maria Entrega" in text and str(user_id) in text
    assert "bot bloqueado" in text
    assert EMAIL not in text and CHAT_ID not in text


def test_admin_detail_escapes_html(admin, session_factory):
    episode_id = add_full_episode(session_factory, 1, title="<script>alert(1)</script>")
    text = admin.get(f"/admin/episodios/{episode_id}").text
    assert "<script>alert(1)</script>" not in text


def test_admin_detail_unknown_episode_is_404(admin):
    assert admin.get("/admin/episodios/999").status_code == 404


def test_retry_runs_pipeline_in_background_and_redirects(admin, session_factory, world):
    episode_id = add_failed_researching(session_factory)
    assert "boom-pesquisa" in admin.get("/admin").text

    response = admin.post(f"/admin/episodios/{episode_id}/retry", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == f"/admin/episodios/{episode_id}"
    episode = load_episode(session_factory, episode_id)
    assert episode.status == EpisodeStatus.PUBLISHED
    assert episode.failed_stage is None and episode.error_message is None
    assert world.source.calls  # o pipeline rodou com os fakes injetados
    assert "boom-pesquisa" not in admin.get("/admin").text


def test_retry_double_click_says_already_running(admin, session_factory, tmp_path):
    episode_id = add_failed_researching(session_factory)

    with episode_lock(tmp_path / "locks", episode_id):  # o primeiro clique ainda roda
        response = admin.post(f"/admin/episodios/{episode_id}/retry", follow_redirects=True)

    assert response.status_code in (200, 409)
    assert "já em execução" in response.text.lower()
    assert load_episode(session_factory, episode_id).status == EpisodeStatus.FAILED


def test_retry_unknown_episode_is_404(admin):
    assert admin.post("/admin/episodios/999/retry", follow_redirects=False).status_code == 404


def test_manual_episode_is_created_and_run(admin, session_factory, world):
    response = admin.post("/admin/episodios", follow_redirects=False)

    assert response.status_code == 303
    with session_factory() as session:
        episode = session.query(Episode).one()
    assert response.headers["location"] == f"/admin/episodios/{episode.id}"
    assert episode.period_key is None
    assert load_episode(session_factory, episode.id).status == EpisodeStatus.PUBLISHED
    assert world.source.calls


def test_admin_actions_do_not_log_personal_data(admin, session_factory, caplog):
    caplog.set_level(logging.DEBUG)
    user_id = add_user(session_factory)
    add_failed_researching(session_factory)
    admin.post("/admin/episodios/1/retry", follow_redirects=True)
    admin.post("/admin/episodios", follow_redirects=True)
    admin.get(f"/admin/episodios/{add_full_episode(session_factory, 5, user_id=user_id)}")

    assert EMAIL not in caplog.text
    assert CHAT_ID not in caplog.text
    assert PASSWORD not in caplog.text
