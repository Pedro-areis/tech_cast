from datetime import UTC, datetime

from techcast.news.dedup import deduplicate, normalize_title, titles_match
from techcast.news.sources import CollectedNews


def news(title: str, url: str, day: int, source: str = "Veículo") -> CollectedNews:
    return CollectedNews(
        title=title,
        url=url,
        source_name=source,
        published_at=datetime(2026, 11, day, 12, tzinfo=UTC),
        summary="",
    )


def test_normalize_title_ignores_case_accents_and_punctuation():
    assert (
        normalize_title("  Anatel APROVA leilão do 6G — veja!  ")
        == "anatel aprova leilao do 6g veja"
    )


def test_titles_match_near_duplicates_but_not_different_news():
    a = normalize_title("Apple lança o iPhone 18 com tela maior")
    assert titles_match(a, normalize_title("Apple lança iPhone 18 com tela maior"))
    assert not titles_match(a, normalize_title("Apple adia o iPhone 18 com tela maior"))
    assert not titles_match(
        normalize_title("Apple lança iPhone 18"), normalize_title("Apple adia iPhone 18")
    )


def test_same_url_keeps_the_oldest():
    original = news("Título A", "https://a.example/x", day=24, source="Original")
    repost = news("Outro título", "https://a.example/x", day=26, source="Repost")
    assert deduplicate([repost, original]) == [original]


def test_similar_title_keeps_the_oldest():
    first = news("Chipmaker unveils 2nm roadmap", "https://a.example/1", day=24)
    again = news("Chipmaker unveils 2nm roadmap!", "https://b.example/2", day=25)
    assert deduplicate([again, first]) == [first]


def test_distinct_news_are_kept_in_chronological_order():
    items = [
        news("Chipmaker delays 2nm roadmap", "https://a.example/2", day=26),
        news("Chipmaker unveils 2nm roadmap", "https://a.example/1", day=24),
        news("Anatel aprova leilão do 6G", "https://b.example/1", day=25),
    ]
    assert [item.url for item in deduplicate(items)] == [
        "https://a.example/1",
        "https://b.example/1",
        "https://a.example/2",
    ]


def test_tie_on_date_keeps_the_first_in_the_list():
    a = news("Mesmo título", "https://a.example/1", day=24, source="A")
    b = news("Mesmo título", "https://b.example/1", day=24, source="B")
    assert deduplicate([a, b]) == [a]
