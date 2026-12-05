"""Curadoria e roteiro (`content/generation.py`) com o `FakeLLMProvider`.

As respostas são escritas à mão e curtas; para isso, a faixa de palavras é reduzida
(`OPTIONS`). O teste com respostas reais gravadas, na faixa padrão, fica em
`test_scripting_recorded.py`.
"""

import json
from datetime import UTC, datetime

import pytest

from techcast.content.generation import (
    COPY_MIN_WORDS,
    GenerationOptions,
    ScriptGenerationError,
    generate,
)
from techcast.content.llm import LLMError
from techcast.content.prompts import format_period
from techcast.content.schemas import Category, Curation, Script, SourceItem
from tests.fakes import FakeLLMProvider

START = datetime(2026, 11, 23, tzinfo=UTC)
END = datetime(2026, 11, 30, tzinfo=UTC)
OPTIONS = GenerationOptions(min_words=30, max_words=200, invalid_output_retries=2)

ITEMS = [
    SourceItem(1, "Apple lança iPhone dobrável", "Tecnoblog", START, "A Apple apresentou..."),
    SourceItem(2, "iPhone Fold é oficial", "The Verge", START, "Apple unveiled..."),
    SourceItem(3, "Falha crítica no OpenSSL", "BleepingComputer", START, "Uma falha..."),
    SourceItem(4, "Oferta: fone com 50% off", "Canaltech", START, "Promoção..."),
]


def words(n: int, word: str = "palavra") -> str:
    return " ".join([word] * n)


def curation_json(stories=None) -> str:
    stories = stories or [
        {"title": "iPhone dobrável", "category": "mobile", "is_rumor": False, "item_ids": [1, 2]},
        {"title": "Falha no OpenSSL", "category": "seguranca", "is_rumor": False, "item_ids": [3]},
    ]
    return json.dumps({"stories": stories})


def script_json(sections=None, title: str = "Episódio") -> str:
    sections = sections or [
        {"kind": "opening", "heading": "Abertura", "text": words(10)},
        {"kind": "story", "heading": "OpenSSL", "text": words(20), "story_numbers": [2]},
        {"kind": "story", "heading": "iPhone", "text": words(20), "story_numbers": [1]},
        {"kind": "closing", "heading": "Até a próxima", "text": words(10)},
    ]
    return json.dumps({"title": title, "sections": sections})


def run(llm: FakeLLMProvider, options: GenerationOptions = OPTIONS):
    return generate(ITEMS, llm, period_start=START, period_end=END, options=options)


def test_valid_responses_produce_script_and_stories_in_spoken_order():
    llm = FakeLLMProvider([curation_json(), script_json()])

    result = run(llm)

    # O roteiro tratou a pauta 2 (OpenSSL) antes da 1: as pautas e os números do roteiro
    # passam a seguir a ordem de fala.
    assert [s.title for s in result.stories] == ["Falha no OpenSSL", "iPhone dobrável"]
    assert [s.story_numbers for s in result.script.sections] == [[], [1], [2], []]
    assert result.stories[1].item_ids == [1, 2]
    assert result.stories[0].category is Category.SECURITY
    assert result.script.word_count == 60
    assert len(result.responses) == 2
    assert result.input_tokens > 0


def test_prompts_carry_items_schema_and_period():
    llm = FakeLLMProvider([curation_json(), script_json()])

    run(llm)

    (curation_prompt, curation_schema), (script_prompt, script_schema) = llm.calls
    assert "[4] (Canaltech, 2026-11-23) Oferta: fone com 50% off" in curation_prompt
    assert curation_schema == Curation.model_json_schema()
    assert script_schema == Script.model_json_schema()
    # Só as notícias das pautas escolhidas vão para o roteiro.
    assert "Oferta" not in script_prompt
    assert "PAUTA 1 (mobile): iPhone dobrável" in script_prompt
    assert "de 23 a 29 de novembro de 2026" in script_prompt
    # O LLM recebe a faixa-alvo, mais estreita que a aceita.
    assert "Entre 98 e 166 palavras" in script_prompt


def test_rumor_is_flagged_in_script_prompt():
    stories = [
        {"title": "Rumor do GTA 6", "category": "cultura", "is_rumor": True, "item_ids": [1]}
    ]
    sections = [
        {"kind": "opening", "heading": "Oi", "text": words(10)},
        {"kind": "story", "heading": "GTA", "text": words(30), "story_numbers": [1]},
        {"kind": "closing", "heading": "Tchau", "text": words(10)},
    ]
    llm = FakeLLMProvider([curation_json(stories), script_json(sections)])

    result = run(llm)

    assert "PAUTA 1 [RUMOR] (cultura): Rumor do GTA 6" in llm.calls[1][0]
    assert result.stories[0].is_rumor is True


def test_curation_drops_unknown_and_repeated_ids():
    stories = [
        {"title": "A", "category": "mobile", "is_rumor": False, "item_ids": [1, 99]},
        {"title": "B", "category": "mobile", "is_rumor": False, "item_ids": [1, 2]},
        {"title": "C", "category": "outra", "is_rumor": False, "item_ids": [42]},
    ]
    sections = [
        {"kind": "opening", "heading": "Oi", "text": words(10)},
        {"kind": "story", "heading": "A e B", "text": words(30), "story_numbers": [1, 2]},
        {"kind": "closing", "heading": "Tchau", "text": words(10)},
    ]
    llm = FakeLLMProvider([curation_json(stories), script_json(sections)])

    result = run(llm)

    # 99 e 42 não existem; o 1 já estava na pauta A. A pauta C fica vazia e sai.
    assert [(s.title, s.item_ids) for s in result.stories] == [("A", [1]), ("B", [2])]


def test_invalid_json_triggers_retry_with_reasons_in_prompt():
    llm = FakeLLMProvider(["isto não é JSON", curation_json(), script_json()])

    result = run(llm)

    assert len(result.stories) == 2
    assert len(llm.calls) == 3
    retry_prompt = llm.calls[1][0]
    assert retry_prompt.startswith(llm.calls[0][0])
    assert "resposta anterior foi recusada" in retry_prompt


def test_category_outside_the_list_is_invalid():
    bad = curation_json([{"title": "X", "category": "fofoca", "is_rumor": False, "item_ids": [1]}])
    llm = FakeLLMProvider([bad, curation_json(), script_json()])

    run(llm)

    assert "stories.0.category" in llm.calls[1][0]


def test_invalid_output_exhausts_retries_and_raises():
    llm = FakeLLMProvider(["{}", "{}", "{}"])

    with pytest.raises(ScriptGenerationError, match="curadoria: resposta inválida em 3") as exc:
        run(llm)

    assert len(llm.calls) == 3  # 1 chamada + 2 novas tentativas
    assert len(exc.value.responses) == 3


@pytest.mark.parametrize(
    ("sections", "expected"),
    [
        (  # pauta 1 sem seção
            [
                {"kind": "opening", "heading": "Oi", "text": words(10)},
                {"kind": "story", "heading": "S", "text": words(30), "story_numbers": [2]},
                {"kind": "closing", "heading": "Tchau", "text": words(10)},
            ],
            "pautas sem seção no roteiro: [1]",
        ),
        (  # pauta inexistente
            [
                {"kind": "opening", "heading": "Oi", "text": words(10)},
                {"kind": "story", "heading": "S", "text": words(30), "story_numbers": [1, 2, 7]},
                {"kind": "closing", "heading": "Tchau", "text": words(10)},
            ],
            "cita pautas que não existem: [7]",
        ),
        (  # seção de pauta sem fonte
            [
                {"kind": "opening", "heading": "Oi", "text": words(10)},
                {"kind": "story", "heading": "Solta", "text": words(5)},
                {"kind": "story", "heading": "S", "text": words(30), "story_numbers": [1, 2]},
                {"kind": "closing", "heading": "Tchau", "text": words(10)},
            ],
            "a seção 'Solta' não indica a pauta",
        ),
        (  # sem abertura
            [
                {"kind": "story", "heading": "S", "text": words(30), "story_numbers": [1, 2]},
                {"kind": "story", "heading": "S2", "text": words(30), "story_numbers": [1]},
                {"kind": "closing", "heading": "Tchau", "text": words(10)},
            ],
            "a primeira seção precisa ser a abertura",
        ),
        (  # curto demais
            [
                {"kind": "opening", "heading": "Oi", "text": words(3)},
                {"kind": "story", "heading": "S", "text": words(5), "story_numbers": [1, 2]},
                {"kind": "closing", "heading": "Tchau", "text": words(3)},
            ],
            "o roteiro tem 11 palavras; precisa ter entre 98 e 166",
        ),
        (  # longo demais
            [
                {"kind": "opening", "heading": "Oi", "text": words(10)},
                {"kind": "story", "heading": "S", "text": words(250), "story_numbers": [1, 2]},
                {"kind": "closing", "heading": "Tchau", "text": words(10)},
            ],
            "o roteiro tem 270 palavras",
        ),
    ],
)
def test_invalid_script_is_retried_with_the_problem(sections, expected):
    llm = FakeLLMProvider([curation_json(), script_json(sections), script_json()])

    run(llm)

    assert len(llm.calls) == 3
    assert expected in llm.calls[2][0]


def test_copied_passage_is_rejected():
    summary = (
        "A empresa confirmou nesta terça que o novo processador terá doze núcleos e chegará "
        "às lojas em março"
    )
    items = [SourceItem(1, "Novo chip", "Tecnoblog", START, summary)]
    stories = [{"title": "Chip", "category": "produtos", "is_rumor": False, "item_ids": [1]}]
    copied = [
        {"kind": "opening", "heading": "Oi", "text": words(10)},
        {
            "kind": "story",
            "heading": "Chip",
            "text": f"Segundo o Tecnoblog, {summary.lower()}. " + words(20),
            "story_numbers": [1],
        },
        {"kind": "closing", "heading": "Tchau", "text": words(10)},
    ]
    rewritten = [dict(s) for s in copied]
    rewritten[1]["text"] = "O Tecnoblog conta que o chip novo tem doze núcleos. " + words(30)
    llm = FakeLLMProvider([curation_json(stories), script_json(copied), script_json(rewritten)])

    result = generate(items, llm, period_start=START, period_end=END, options=OPTIONS)

    assert "trecho copiado de uma matéria" in llm.calls[2][0]
    assert result.script.sections[1].text.startswith("O Tecnoblog conta")
    assert COPY_MIN_WORDS == 12


def test_llm_error_is_not_retried_here():
    # O provedor já tentou de novo por conta própria; aqui o erro só passa adiante.
    llm = FakeLLMProvider([LLMError("503 depois de 4 tentativas")])

    with pytest.raises(LLMError):
        run(llm)

    assert len(llm.calls) == 1


def test_no_items_fails_without_calling_llm():
    llm = FakeLLMProvider([])

    with pytest.raises(ScriptGenerationError, match="nenhuma notícia"):
        generate([], llm, period_start=START, period_end=END, options=OPTIONS)


def test_default_target_words():
    assert GenerationOptions().target_words == (1800, 2100)


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (datetime(2026, 11, 23), datetime(2026, 11, 30), "de 23 a 29 de novembro de 2026"),
        (
            datetime(2026, 11, 30),
            datetime(2026, 12, 7),
            "de 30 de novembro a 6 de dezembro de 2026",
        ),
        (
            datetime(2026, 12, 28),
            datetime(2027, 1, 4),
            "de 28 de dezembro de 2026 a 3 de janeiro de 2027",
        ),
    ],
)
def test_format_period(start, end, expected):
    assert format_period(start, end) == expected
