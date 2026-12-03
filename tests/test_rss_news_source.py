"""Testes do `RssNewsSource` com feeds gravados em `tests/fixtures/feeds/`.

Nenhum teste vai à internet: o `httpx.MockTransport` recebe cada pedido e responde com
uma função local (`_serve`), que devolve o arquivo do fixture, um erro HTTP ou uma
falha de conexão, conforme a URL.
"""

import json
import logging
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from techcast.config import Settings
from techcast.logging import JsonFormatter
from techcast.news.rss import USER_AGENT, FeedConfig, RssNewsSource, load_feeds

FIXTURES = Path(__file__).parent / "fixtures" / "feeds"
START = datetime(2026, 11, 23, tzinfo=UTC)
END = datetime(2026, 11, 30, tzinfo=UTC)

BR = FeedConfig(name="Veículo BR", url="https://feeds.example/br.xml", lang="pt")
EN = FeedConfig(name="Foreign Outlet", url="https://feeds.example/en.atom", lang="en")
BROKEN = FeedConfig(name="Quebrado", url="https://feeds.example/broken.xml")
HTTP_500 = FeedConfig(name="Fora do ar", url="https://feeds.example/500.xml")
OFFLINE = FeedConfig(name="Sem conexão", url="https://offline.example/feed")

_FILES = {BR.url: "rss_br.xml", EN.url: "atom_en.xml", BROKEN.url: "broken.xml"}


def _serve(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    if url == OFFLINE.url:
        raise httpx.ConnectError("conexão recusada", request=request)
    if url == HTTP_500.url:
        return httpx.Response(500, text="erro interno")
    return httpx.Response(200, content=(FIXTURES / _FILES[url]).read_bytes())


def make_source(feeds: list[FeedConfig], **kwargs) -> RssNewsSource:
    return RssNewsSource(feeds, transport=httpx.MockTransport(_serve), **kwargs)


def test_returns_only_items_in_the_period_without_duplicates():
    items = make_source([BR, EN]).fetch(START, END)

    titles = [item.title for item in items]
    assert titles == [
        "Anatel aprova leilão do 6G – veja o que muda",  # 25/11, BR
        "Review: o notebook mais leve do ano",  # 26/11, BR
        "Chipmaker unveils 2nm roadmap",  # 28/11, EN (a republicação "!" saiu)
        "Chipmaker delays 2nm roadmap",  # 29/11, EN (assunto parecido, fica)
    ]
    assert all(START <= item.published_at < END for item in items)
    urls = [item.url for item in items]
    assert len(urls) == len(set(urls))


def test_items_are_normalized():
    items = {item.title: item for item in make_source([BR, EN]).fetch(START, END)}

    anatel = items["Anatel aprova leilão do 6G – veja o que muda"]
    assert anatel.url == "https://veiculo-br.example/2026/11/anatel-6g/"  # canônica
    assert anatel.source_name == "Veículo BR"
    # 10:30 -0300 virou 13:30 UTC, com fuso
    assert anatel.published_at == datetime(2026, 11, 25, 13, 30, tzinfo=UTC)
    assert anatel.summary == "A Anatel aprovou o edital & o cronograma."  # sem HTML nem script

    # Atom com só <updated>: a data de atualização é usada
    chip = items["Chipmaker unveils 2nm roadmap"]
    assert chip.published_at == datetime(2026, 11, 28, 8, tzinfo=UTC)
    assert chip.summary == "The company detailed its 2nm plans."


def test_summary_is_truncated_to_the_configured_size():
    items = make_source([BR], summary_max_chars=120).fetch(START, END)
    review = next(item for item in items if item.title.startswith("Review"))
    # sem <description>, o resumo veio do content:encoded (a matéria inteira)
    assert review.summary.startswith("Testamos o notebook")
    assert len(review.summary) <= 120
    assert review.summary.endswith("…")


def test_cross_feed_duplicate_keeps_the_oldest():
    # o feed EN repostou a matéria da Anatel (mesma URL canônica) dois dias depois
    items = make_source([EN, BR]).fetch(START, END)
    anatel = [item for item in items if "anatel-6g" in item.url]
    assert len(anatel) == 1
    assert anatel[0].source_name == "Veículo BR"


def test_failing_feeds_are_logged_and_skipped(caplog):
    source = make_source([BROKEN, HTTP_500, BR, OFFLINE, EN])

    with caplog.at_level(logging.WARNING, logger="techcast.news.rss"):
        items = source.fetch(START, END)  # nenhuma exceção

    assert len(items) == 4  # os dois feeds bons foram coletados normalmente
    warnings = {record.feed: record for record in caplog.records if record.levelname == "WARNING"}
    assert set(warnings) == {"Quebrado", "Fora do ar", "Sem conexão"}
    assert warnings["Fora do ar"].error_type == "HTTPStatusError"
    assert warnings["Sem conexão"].error_type == "ConnectError"
    assert warnings["Quebrado"].error_type == "ValueError"
    # o aviso sai em JSON com a etapa, como o resto dos logs
    payload = json.loads(JsonFormatter().format(warnings["Fora do ar"]))
    assert payload["stage"] == "research"
    assert payload["feed"] == "Fora do ar"


def test_all_feeds_failing_returns_empty_list():
    assert make_source([BROKEN, HTTP_500, OFFLINE]).fetch(START, END) == []


def test_sends_user_agent():
    seen: list[str] = []

    def serve(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["User-Agent"])
        return _serve(request)

    RssNewsSource([BR], transport=httpx.MockTransport(serve)).fetch(START, END)
    assert seen == [USER_AGENT]


def test_rejects_naive_datetimes():
    with pytest.raises(ValueError, match="fuso"):
        make_source([BR]).fetch(datetime(2026, 11, 23), END)


# ---------- lista de feeds (RF08) ----------


def test_load_feeds_reads_toml(tmp_path):
    path = tmp_path / "feeds.toml"
    path.write_text(
        '[[feed]]\nname = "A"\nurl = "https://a.example/feed"\nlang = "pt"\n\n'
        '[[feed]]\nname = "B"\nurl = "https://b.example/feed"\n',
        encoding="utf-8",
    )
    assert load_feeds(path) == [
        FeedConfig(name="A", url="https://a.example/feed", lang="pt"),
        FeedConfig(name="B", url="https://b.example/feed", lang=""),
    ]


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("", "nenhum"),
        ('[[feed]]\nurl = "https://a.example/"\n', "name"),
        ('[[feed]]\nname = "A"\nurl = "ftp://a.example/"\n', "url"),
        (
            '[[feed]]\nname = "A"\nurl = "https://a.example/"\n'
            '[[feed]]\nname = "A"\nurl = "https://b.example/"\n',
            "repetido",
        ),
    ],
)
def test_load_feeds_rejects_invalid_config(tmp_path, content, message):
    path = tmp_path / "feeds.toml"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        load_feeds(path)


def test_project_feed_list_is_valid():
    """O `config/feeds.toml` do repositório tem os 18 feeds do ADR 0003."""
    feeds = load_feeds(Path(__file__).parents[1] / "config" / "feeds.toml")
    assert len(feeds) == 18
    assert sum(feed.lang == "pt" for feed in feeds) == 9


def test_from_settings_uses_environment(tmp_path, monkeypatch):
    path = tmp_path / "feeds.toml"
    path.write_text('[[feed]]\nname = "A"\nurl = "https://a.example/feed"\n', encoding="utf-8")
    monkeypatch.setenv("NEWS_FEEDS_FILE", str(path))
    monkeypatch.setenv("NEWS_SUMMARY_MAX_CHARS", "200")
    source = RssNewsSource.from_settings(Settings(_env_file=None))
    assert [feed.name for feed in source.feeds] == ["A"]
    assert source.summary_max_chars == 200
