"""Coleta real nos feeds do `config/feeds.toml`. Fora da suíte padrão (vai à internet).

Rodar: uv run pytest -m live tests/test_rss_live.py -s
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from techcast.news.rss import RssNewsSource, load_feeds

FEEDS_FILE = Path(__file__).parents[1] / "config" / "feeds.toml"


@pytest.mark.live
def test_collects_last_week_from_real_feeds():
    end = datetime.now(UTC)
    start = end - timedelta(days=7)
    items = RssNewsSource(load_feeds(FEEDS_FILE)).fetch(start, end)

    by_source: dict[str, int] = {}
    for item in items:
        by_source[item.source_name] = by_source.get(item.source_name, 0) + 1
    print(f"\n{len(items)} itens de {len(by_source)} veículos: {sorted(by_source.items())}")

    assert len(items) > 50
    assert all(start <= item.published_at < end for item in items)
    assert len({item.url for item in items}) == len(items)
    assert max(len(item.summary) for item in items) <= 500
