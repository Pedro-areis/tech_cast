import time
from datetime import UTC, datetime

import pytest

from techcast.news.normalize import canonical_url, clean_text, struct_time_to_utc, truncate


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        # rastreio, fragmento e host em maiúsculas saem
        (
            "https://Site.Example/a/b/?utm_source=rss&utm_medium=feed#comentarios",
            "https://site.example/a/b/",
        ),
        # parâmetros que importam ficam, em ordem alfabética; fbclid sai
        (
            "https://site.example/busca?q=ia&fbclid=abc&page=2",
            "https://site.example/busca?page=2&q=ia",
        ),
        # porta padrão sai, porta diferente fica
        ("https://site.example:443/x", "https://site.example/x"),
        ("http://site.example:8080/x", "http://site.example:8080/x"),
        # sem caminho vira "/"; a barra final não é mexida
        ("https://site.example", "https://site.example/"),
        ("https://site.example/noticia", "https://site.example/noticia"),
    ],
)
def test_canonical_url(raw, expected):
    assert canonical_url(raw) == expected


def test_canonical_url_is_idempotent():
    url = "https://Site.Example/a?b=2&a=1&utm_x=3"
    assert canonical_url(canonical_url(url)) == canonical_url(url)


def test_clean_text_removes_tags_scripts_and_entities():
    raw = (
        "<p>A <strong>Anatel</strong> &amp; o 6G&#8230;</p>\n"
        "<script>track()</script><style>p{}</style>"
    )
    assert clean_text(raw) == "A Anatel & o 6G…"


def test_clean_text_keeps_escaped_brackets_as_text():
    assert clean_text("use &lt;b&gt; para negrito") == "use <b> para negrito"


def test_truncate_keeps_short_text():
    assert truncate("curto", 10) == "curto"


def test_truncate_cuts_on_word_boundary():
    result = truncate("uma frase com várias palavras longas", 20)
    assert result == "uma frase com…"
    assert len(result) <= 20


def test_truncate_cuts_a_single_huge_word():
    assert truncate("a" * 50, 10) == "a" * 9 + "…"


def test_struct_time_to_utc_is_timezone_aware():
    # o feedparser já entrega a data em UTC como struct_time
    value = time.strptime("2026-11-25 13:30:00", "%Y-%m-%d %H:%M:%S")
    assert struct_time_to_utc(value) == datetime(2026, 11, 25, 13, 30, tzinfo=UTC)
