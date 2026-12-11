"""`GET /feed.xml` e `GET /audio/{key}` (`web/feed.py`).

Pontos de injeção (override com `app.dependency_overrides`):
- `techcast.web.feed.get_storage` -> `LocalAudioStorage`
- `techcast.db.session.get_session` -> sessão do banco de teste
- `techcast.config.get_settings` -> `Settings`
"""

import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import pytest
from fastapi.testclient import TestClient

from techcast.audio.storage import LocalAudioStorage
from techcast.config import Settings, get_settings
from techcast.db.session import get_session
from techcast.episodes.models import Episode, EpisodeStage, EpisodeStatus
from tests.lazy import lazy
from tests.test_audio_stage import SCRIPT

feed = lazy("techcast.web.feed")
ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
BASE = "https://podcast.example.org"
MP3 = bytes(range(256)) * 40  # 10240 bytes


def make_settings(**overrides) -> Settings:
    defaults = {
        "public_base_url": BASE,
        "podcast_description": "Notícias de tecnologia da semana",
        "podcast_image_url": "https://podcast.example.org/cover.jpg",
        "podcast_owner_name": "Dono do Podcast",
        "podcast_owner_email": "podcast@example.org",
        "audio_bitrate_kbps": 64,
    }
    return Settings(_env_file=None, **{**defaults, **overrides})


@pytest.fixture
def storage(tmp_path) -> LocalAudioStorage:
    return LocalAudioStorage(tmp_path / "audio")


@pytest.fixture
def make_client(storage, session_factory):
    from techcast.web.app import app

    def build(settings: Settings | None = None) -> TestClient:
        def override_session():
            with session_factory() as session:
                yield session

        app.dependency_overrides[feed.get_storage] = lambda: storage
        app.dependency_overrides[get_session] = override_session
        app.dependency_overrides[get_settings] = lambda: settings or make_settings()
        return TestClient(app)

    yield build
    app.dependency_overrides.clear()


def add_episode(
    session_factory,
    storage,
    n: int,
    status=EpisodeStatus.PUBLISHED,
    published=datetime(2026, 12, 1, 12, 0, tzinfo=UTC),
    script=SCRIPT,
    with_audio=True,
) -> Episode:
    with session_factory() as session:
        episode = Episode(
            period_key=f"2026-W{40 + n}",
            period_start=datetime(2026, 11, 23, tzinfo=UTC),
            period_end=datetime(2026, 11, 30, tzinfo=UTC),
            status=status,
            # o CHECK do banco exige failed_stage se, e só se, status == failed
            failed_stage=EpisodeStage.SYNTHESIZING if status == EpisodeStatus.FAILED else None,
            error_message="falha de teste" if status == EpisodeStatus.FAILED else None,
            script=script,
            audio_path=f"techcast-2026-W{40 + n}.mp3",
            updated_at=published,
        )
        session.add(episode)
        session.commit()
        if with_audio:
            storage.save(episode.audio_path, MP3)
        return episode


def parse(response) -> ET.Element:
    return ET.fromstring(response.content)


# --- feed.xml ----------------------------------------------------------------------------


def test_feed_is_valid_rss_with_channel_fields(make_client):
    response = make_client().get("/feed.xml")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/rss+xml")
    assert "utf-8" in response.headers["content-type"].lower()
    root = parse(response)
    assert root.tag == "rss"
    assert root.attrib["version"] == "2.0"
    channel = root.find("channel")
    assert channel.findtext("title") == "TechCast"
    assert channel.findtext("link") == BASE
    assert channel.findtext("description") == "Notícias de tecnologia da semana"
    assert channel.findtext("language") == "pt-br"
    assert channel.findtext(f"{ITUNES}author")
    assert channel.find(f"{ITUNES}image").attrib["href"] == "https://podcast.example.org/cover.jpg"
    owner = channel.find(f"{ITUNES}owner")
    assert owner.findtext(f"{ITUNES}name") == "Dono do Podcast"
    assert owner.findtext(f"{ITUNES}email") == "podcast@example.org"
    assert channel.find(f"{ITUNES}category").attrib["text"] == "Technology"
    assert channel.findtext(f"{ITUNES}explicit") == "false"
    assert channel.findtext(f"{ITUNES}type") == "episodic"


def test_feed_title_follows_settings(make_client):
    root = parse(make_client(make_settings(podcast_title="Meu Cast")).get("/feed.xml"))
    assert root.find("channel").findtext("title") == "Meu Cast"


def test_feed_without_episodes_has_no_items(make_client):
    assert parse(make_client().get("/feed.xml")).findall("channel/item") == []


def test_item_fields(make_client, session_factory, storage):
    episode = add_episode(session_factory, storage, 1)

    item = parse(make_client().get("/feed.xml")).find("channel/item")

    assert item.findtext("title") == SCRIPT["title"]
    assert item.findtext("description") is not None
    guid = item.find("guid")
    assert guid.text == f"techcast-episode-{episode.id}"
    assert guid.attrib["isPermaLink"] == "false"
    assert parsedate_to_datetime(item.findtext("pubDate")) == datetime(
        2026, 12, 1, 12, 0, tzinfo=UTC
    )
    enclosure = item.find("enclosure")
    assert enclosure.attrib["url"] == f"{BASE}/audio/{episode.audio_path}"
    assert enclosure.attrib["length"] == str(len(MP3))
    assert enclosure.attrib["type"] == "audio/mpeg"
    expected = len(MP3) * 8 / (64 * 1000)
    assert abs(int(item.findtext(f"{ITUNES}duration")) - expected) <= 1


def test_item_description_lists_the_sources(make_client, session_factory, storage):
    from sqlalchemy import select

    from techcast.episodes.models import EpisodeNewsItem, Story
    from techcast.news.models import NewsItem

    episode = add_episode(session_factory, storage, 1)
    with session_factory() as session:
        ep = session.get(Episode, episode.id)
        story = Story(position=1, title="Pauta", category="mobile")
        ep.stories.append(story)
        news = NewsItem(
            title="Título da notícia usada",
            url="https://example.com/usada",
            source_name="Tecnoblog",
            published_at=datetime(2026, 11, 24, tzinfo=UTC),
            summary="",
        )
        ep.news_links.append(EpisodeNewsItem(news_item=news, story=story))
        session.commit()
        assert session.scalars(select(Story)).all()

    description = parse(make_client().get("/feed.xml")).find("channel/item").findtext("description")

    assert "Tecnoblog" in description
    assert "Título da notícia usada" in description


def test_only_published_episodes_most_recent_first(make_client, session_factory, storage):
    old = add_episode(session_factory, storage, 1, published=datetime(2026, 11, 1, tzinfo=UTC))
    new = add_episode(session_factory, storage, 2, published=datetime(2026, 12, 1, tzinfo=UTC))
    for n, status in enumerate(
        [EpisodeStatus.PENDING, EpisodeStatus.DISTRIBUTING, EpisodeStatus.FAILED], start=3
    ):
        add_episode(session_factory, storage, n, status=status, with_audio=False)

    items = parse(make_client().get("/feed.xml")).findall("channel/item")

    assert [i.findtext("guid") for i in items] == [
        f"techcast-episode-{new.id}",
        f"techcast-episode-{old.id}",
    ]


def test_guid_is_stable_across_requests(make_client, session_factory, storage):
    add_episode(session_factory, storage, 1)
    client = make_client()

    first = parse(client.get("/feed.xml")).find("channel/item/guid").text
    second = parse(client.get("/feed.xml")).find("channel/item/guid").text

    assert first == second


def test_feed_without_public_base_url_is_503_with_clear_message(make_client):
    response = make_client(make_settings(public_base_url="")).get("/feed.xml")

    assert response.status_code == 503
    assert "PUBLIC_BASE_URL" in response.text


# --- /audio/{key} ------------------------------------------------------------------------


def test_audio_returns_the_mp3(make_client, storage):
    storage.save("techcast-2026-W49.mp3", MP3)

    response = make_client().get("/audio/techcast-2026-W49.mp3")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("audio/mpeg")
    assert response.content == MP3


def test_audio_supports_range(make_client, storage):
    storage.save("a.mp3", MP3)

    response = make_client().get("/audio/a.mp3", headers={"Range": "bytes=10-19"})

    assert response.status_code == 206
    assert response.content == MP3[10:20]
    assert response.headers["content-range"] == f"bytes 10-19/{len(MP3)}"


def test_audio_missing_is_404(make_client):
    assert make_client().get("/audio/nao-existe.mp3").status_code == 404


@pytest.mark.parametrize(
    "path",
    ["/audio/..%2Fsecret.txt", "/audio/%2e%2e%2Fsecret.txt", "/audio/a%2Fb.mp3", "/audio/.oculto"],
)
def test_audio_invalid_key_is_404_never_500(make_client, storage, tmp_path, path):
    (tmp_path / "secret.txt").write_bytes(b"segredo")
    (tmp_path / "audio" / ".oculto").write_bytes(b"x")

    response = make_client().get(path)

    assert response.status_code == 404
    assert b"segredo" not in response.content
