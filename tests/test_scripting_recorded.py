"""Replay de respostas reais do Gemini, gravadas por `test_scripting_live.py`
(`RECORD_LLM_FIXTURES=1`), na faixa de palavras padrão (1.500 a 2.250).

O fixture guarda só título, veículo e data das notícias que entraram em pautas (os
resumos não vão para o git), então a checagem de cópia não tem o que comparar aqui;
ela é coberta em `test_content_generation.py`.
"""

import json
from datetime import datetime
from pathlib import Path

import pytest

from techcast.content.generation import GenerationOptions, ScriptGenerationError, generate
from techcast.content.schemas import SectionKind, SourceItem
from tests.fakes import FakeLLMProvider

FIXTURE = Path(__file__).parent / "fixtures" / "llm" / "gemini_week.json"


def load() -> tuple[list[SourceItem], list[str], datetime, datetime]:
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    items = [
        SourceItem(
            id=item["id"],
            title=item["title"],
            source_name=item["source_name"],
            published_at=datetime.fromisoformat(item["published_at"]),
            summary="",
        )
        for item in data["items"]
    ]
    start = datetime.fromisoformat(data["period_start"])
    end = datetime.fromisoformat(data["period_end"])
    return items, data["responses"], start, end


def test_recorded_week_produces_valid_script():
    items, responses, start, end = load()
    llm = FakeLLMProvider(responses)

    result = generate(items, llm, period_start=start, period_end=end, options=GenerationOptions())

    script = result.script
    assert 1500 <= script.word_count <= 2250
    assert script.sections[0].kind is SectionKind.OPENING
    assert script.sections[-1].kind is SectionKind.CLOSING
    assert len(result.stories) >= 3
    # Toda pauta tem fonte, e toda notícia citada existe.
    known = {item.id for item in items}
    assert all(story.item_ids and set(story.item_ids) <= known for story in result.stories)
    # Os números das seções seguem a ordem das pautas.
    story_numbers = [n for s in script.sections for n in s.story_numbers]
    assert sorted(set(story_numbers)) == list(range(1, len(result.stories) + 1))


def test_truncated_recorded_script_is_retried():
    items, (curation, script), start, end = load()
    truncated = script[: len(script) // 2]  # como uma resposta cortada por MAX_TOKENS
    llm = FakeLLMProvider([curation, truncated, script])

    result = generate(items, llm, period_start=start, period_end=end, options=GenerationOptions())

    assert len(llm.calls) == 3
    assert "Invalid JSON" in llm.calls[2][0]
    assert result.script.word_count >= 1500


def test_short_limit_rejects_recorded_script():
    # Mesmo roteiro válido, com uma faixa que ele não cumpre: três recusas, e falha.
    items, (curation, script), start, end = load()
    llm = FakeLLMProvider([curation, script, script, script])
    options = GenerationOptions(min_words=100, max_words=500)

    with pytest.raises(ScriptGenerationError, match="roteiro: resposta inválida em 3"):
        generate(items, llm, period_start=start, period_end=end, options=options)
