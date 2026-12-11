"""Pré-filtro sem LLM (`news/prefilter.py`, ADR 0007)."""

import random
import string
import time
from collections import Counter
from datetime import UTC, datetime, timedelta

from techcast.news.models import NewsItem
from tests.lazy import lazy

prefilter = lazy("techcast.news.prefilter")
BASE = datetime(2026, 11, 20, 12, 0, tzinfo=UTC)


def word(n: int) -> str:
    """Palavra única (só letras, 5 letras): títulos sem palavras em comum não se parecem."""
    letters = string.ascii_lowercase
    return "".join(letters[(n // 26**i) % 26] for i in range(5))


def unique_title(n: int) -> str:
    return " ".join(word(n * 4 + k + 1) for k in range(4))


def item(
    id: int, source: str, title: str | None = None, hours_ago: int = 1, url: str | None = None
) -> NewsItem:
    return NewsItem(
        id=id,
        title=title if title is not None else unique_title(id),
        url=url or f"https://example.com/{id}",
        source_name=source,
        published_at=BASE - timedelta(hours=hours_ago),
        summary="",
    )


def ids(items: list[NewsItem]) -> list[int]:
    return [i.id for i in items]


def per_source(items: list[NewsItem]) -> Counter:
    return Counter(i.source_name for i in items)


def test_returns_everything_when_under_the_limit():
    items = [item(1, "A"), item(2, "B"), item(3, "A")]

    assert sorted(ids(prefilter.select_candidates(items, 10))) == [1, 2, 3]
    assert sorted(ids(prefilter.select_candidates(items, 3))) == [1, 2, 3]


def test_never_returns_more_than_max_items():
    items = [item(n, "ABC"[n % 3]) for n in range(1, 61)]

    assert len(prefilter.select_candidates(items, 25)) == 25


def test_is_deterministic_for_the_same_input_and_ignores_input_order():
    items = [item(n, "ABCD"[n % 4], hours_ago=n % 7) for n in range(1, 81)]
    shuffled = items[:]
    random.Random(1).shuffle(shuffled)

    first = prefilter.select_candidates(items, 30)
    second = prefilter.select_candidates(items, 30)
    other_order = prefilter.select_candidates(shuffled, 30)

    assert ids(first) == ids(second)
    assert set(ids(first)) == set(ids(other_order))


def test_small_outlet_enters_whole_and_surplus_goes_to_the_others():
    items = (
        [item(n, "Grande A") for n in range(1, 21)]
        + [item(n, "Grande B") for n in range(21, 41)]
        + [item(n, "Pequeno") for n in range(41, 43)]
    )

    selected = prefilter.select_candidates(items, 12)

    counts = per_source(selected)
    assert len(selected) == 12
    assert counts["Pequeno"] == 2  # cota seria 4, mas só tem 2: entra inteiro
    assert counts["Grande A"] + counts["Grande B"] == 10  # a sobra foi redistribuída
    assert counts["Grande A"] >= 4 and counts["Grande B"] >= 4


def test_every_outlet_gets_at_least_its_quota():
    items = [item(n, "A") for n in range(1, 31)] + [item(n, "B") for n in range(31, 61)]

    counts = per_source(prefilter.select_candidates(items, 20))

    assert counts == {"A": 10, "B": 10}


def test_story_covered_by_more_outlets_comes_before_uncovered_one():
    covered_title = "Apple lança iPhone dobrável com tela flexível"
    items = [
        # No veículo A, a notícia coberta é a mais antiga: só a cobertura a põe na frente.
        item(1, "A", covered_title, hours_ago=100),
        item(2, "A", hours_ago=1),
        item(3, "A", hours_ago=2),
        item(4, "A", hours_ago=3),
        item(5, "B", "Apple lança iPhone dobrável, tela flexível nova", hours_ago=50),
        item(6, "B", hours_ago=1),
        item(7, "B", hours_ago=2),
        item(8, "B", hours_ago=3),
        item(9, "C", "Apple anuncia iPhone dobrável com tela flexível", hours_ago=50),
        item(10, "C", hours_ago=1),
        item(11, "C", hours_ago=2),
        item(12, "C", hours_ago=3),
    ]

    selected = ids(prefilter.select_candidates(items, 6))  # cota de 2 por veículo

    assert {1, 5, 9} <= set(selected)


def test_within_an_outlet_newer_first_then_lower_id_when_no_coverage():
    items = [
        item(1, "A", hours_ago=10),
        item(2, "A", hours_ago=1),
        item(3, "A", hours_ago=1),  # empata com o 2 na data: vence o menor id
        item(4, "A", hours_ago=5),
    ]

    assert set(ids(prefilter.select_candidates(items, 2))) == {2, 3}
    assert set(ids(prefilter.select_candidates(items, 3))) == {2, 3, 4}


def test_3000_items_run_in_under_5_seconds():
    rng = random.Random(7)
    vocabulary = [word(n) for n in range(400)]
    items = [
        item(
            n,
            f"Veiculo {n % 20}",
            " ".join(rng.sample(vocabulary, 8)),
            hours_ago=rng.randint(0, 168),
        )
        for n in range(1, 3001)
    ]

    started = time.perf_counter()
    selected = prefilter.select_candidates(items, 450)
    elapsed = time.perf_counter() - started

    assert len(selected) == 450
    assert elapsed < 5
