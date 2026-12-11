"""Roteiro real: feeds de verdade + Gemini de verdade. Fora da suíte padrão.

Rodar: uv run pytest -m live tests/test_scripting_live.py -s

Precisa de `GEMINI_API_KEY` no `.env`. Gasta 2 chamadas (ou mais, se houver resposta
inválida) do free tier. O roteiro sai em `data/live/script.txt` (fora do git).

Com `RECORD_LLM_FIXTURES=1`, grava as respostas do LLM em `tests/fixtures/llm/` para o
teste de replay (`test_scripting_recorded.py`). Das notícias, guarda só título, veículo
e data das que entraram em alguma pauta: os resumos das matérias não vão para o git.
"""

import json
import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.orm import Session

from techcast.config import Settings
from techcast.content.factory import build_llm_provider
from techcast.content.generation import GenerationOptions
from techcast.content.llm import LLMProvider, LLMResponse
from techcast.content.stage import build_source_items, run_scripting
from techcast.episodes.models import Episode, EpisodeNewsItem, EpisodeStatus
from techcast.news.models import NewsItem
from techcast.news.rss import RssNewsSource

ROOT = Path(__file__).parents[1]
OUT_DIR = ROOT / "data" / "live"
FIXTURES_DIR = Path(__file__).parent / "fixtures" / "llm"


class RecordingLLMProvider(LLMProvider):
    """Repassa ao provedor real e guarda cada resposta e o tempo da chamada."""

    def __init__(self, inner: LLMProvider) -> None:
        self.inner = inner
        self.records: list[tuple[LLMResponse, float]] = []

    def complete(self, prompt: str, *, json_schema: dict[str, Any] | None = None) -> LLMResponse:
        start = time.monotonic()
        response = self.inner.complete(prompt, json_schema=json_schema)
        self.records.append((response, time.monotonic() - start))
        return response


@pytest.mark.live
def test_real_script_has_sections_and_sources(session: Session):
    settings = Settings()
    end = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    start = end - timedelta(days=7)
    news = RssNewsSource.from_settings(settings).fetch(start, end)

    episode = Episode(period_start=start, period_end=end, status=EpisodeStatus.SCRIPTING)
    for item in news:
        episode.news_links.append(
            EpisodeNewsItem(
                news_item=NewsItem(
                    title=item.title,
                    url=item.url,
                    source_name=item.source_name,
                    published_at=item.published_at,
                    summary=item.summary,
                )
            )
        )
    session.add(episode)
    session.commit()

    llm = RecordingLLMProvider(build_llm_provider(settings))
    started = time.monotonic()
    ok = run_scripting(episode, llm, GenerationOptions.from_settings(settings))
    elapsed = time.monotonic() - started

    print(f"\n{len(news)} notícias de {start.date()} a {end.date()}; etapa em {elapsed:.0f} s")
    for number, (response, seconds) in enumerate(llm.records, start=1):
        print(
            f"  chamada {number}: {response.model}, {seconds:.0f} s, "
            f"entrada {response.input_tokens}, saída (+raciocínio) {response.output_tokens}"
        )
    assert ok, episode.error_message

    script = episode.script
    words = sum(len(s["text"].split()) for s in script["sections"])
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    lines = [script["title"], ""]
    for section in script["sections"]:
        lines += [f"## [{section['kind']}] {section['heading']}", section["text"], ""]
    lines.append("PAUTAS E FONTES")
    for story in episode.stories:
        rumor = " [rumor]" if story.is_rumor else ""
        lines.append(f"{story.position}. {story.title} ({story.category}){rumor}")
        for link in story.news_links:
            item = link.news_item
            lines.append(f"   - {item.source_name} {item.published_at:%Y-%m-%d} {item.url}")
    (OUT_DIR / "script.txt").write_text("\n".join(lines), encoding="utf-8")
    print(f"  {words} palavras, {len(script['sections'])} seções, {len(episode.stories)} pautas")
    print(f"  roteiro em {OUT_DIR / 'script.txt'}")

    assert script["sections"][0]["kind"] == "opening"
    assert script["sections"][-1]["kind"] == "closing"
    assert settings.script_min_words <= words <= settings.script_max_words
    assert all(story.news_links for story in episode.stories)  # toda pauta tem fonte

    if os.environ.get("RECORD_LLM_FIXTURES") == "1":
        _record_fixtures(episode, llm, start, end)


def _record_fixtures(
    episode: Episode, llm: RecordingLLMProvider, start: datetime, end: datetime
) -> None:
    items, links = build_source_items(episode)
    used = {local_id for local_id, link in links.items() if link.story is not None}
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    data = {
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "items": [
            {
                "id": item.id,
                "title": item.title,
                "source_name": item.source_name,
                "published_at": item.published_at.isoformat(),
            }
            for item in items
            if item.id in used
        ],
        "responses": [response.text for response, _ in llm.records],
    }
    path = FIXTURES_DIR / "gemini_week.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  fixtures gravados em {path}")
