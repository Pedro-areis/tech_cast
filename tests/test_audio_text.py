"""`audio/text.py`: texto falado e divisão em partes (RF16)."""

import pytest

from techcast.audio.text import speech_paragraphs, split_text
from techcast.content.schemas import Script


def make_script(texts: list[str]) -> Script:
    kinds = ["opening"] + ["story"] * (len(texts) - 2) + ["closing"]
    sections = [
        {"kind": kind, "heading": f"TITULO-{i}", "text": text, "story_numbers": []}
        for i, (kind, text) in enumerate(zip(kinds, texts, strict=True))
    ]
    return Script.model_validate({"title": "TITULO-EPISODIO", "sections": sections})


def normalized(texts: list[str]) -> str:
    return " ".join(" ".join(texts).split())


def test_speech_paragraphs_follow_section_order_and_skip_headings():
    script = make_script(["Olá, ouvintes.", "Primeira pauta.", "Segunda pauta.", "Tchau."])

    result = speech_paragraphs(script)

    assert result == ["Olá, ouvintes.", "Primeira pauta.", "Segunda pauta.", "Tchau."]
    assert not any("TITULO" in paragraph for paragraph in result)


def test_speech_paragraphs_keep_special_characters_and_emojis():
    script = make_script(["Olá 🚀 — “aspas” & cia.", "Ação: R$ 5 mil, 50%!", "Fim ✅."])

    assert speech_paragraphs(script) == [
        "Olá 🚀 — “aspas” & cia.",
        "Ação: R$ 5 mil, 50%!",
        "Fim ✅.",
    ]


def test_short_text_is_a_single_part():
    assert split_text(["Uma frase. Outra frase."], 100) == ["Uma frase. Outra frase."]


def test_empty_input_gives_no_parts():
    assert split_text([], 100) == []
    assert split_text(["", "   "], 100) == []


def test_breaks_between_paragraphs_first():
    paragraphs = ["Primeiro parágrafo aqui.", "Segundo parágrafo aqui."]
    # Cabem os dois só separados: o corte tem de cair entre os parágrafos.
    parts = split_text(paragraphs, 30)
    assert parts == paragraphs


def test_paragraphs_are_packed_up_to_the_limit():
    paragraphs = ["Aaa bbb.", "Ccc ddd.", "Eee fff."]
    parts = split_text(paragraphs, 20)  # "Aaa bbb. Ccc ddd." tem 17
    assert parts == ["Aaa bbb. Ccc ddd.", "Eee fff."]


def test_long_paragraph_breaks_between_sentences():
    paragraph = "Primeira frase longa aqui. Segunda frase longa aqui! Terceira frase longa aqui?"
    parts = split_text([paragraph], 40)
    assert all(len(part) <= 40 for part in parts)
    assert len(parts) >= 2
    # Cada parte termina em fim de frase: nenhuma frase foi quebrada.
    assert all(part[-1] in ".!?…" for part in parts)
    assert normalized(parts) == normalized([paragraph])


def test_ellipsis_ends_a_sentence():
    parts = split_text(["Espera… Agora vai… Pronto."], 17)
    assert all(len(part) <= 17 for part in parts)
    assert all(part[-1] in ".!?…" for part in parts)


def test_sentence_longer_than_limit_breaks_at_last_space_before_limit():
    sentence = "palavra " * 20 + "fim."  # uma única frase de 164 caracteres
    parts = split_text([sentence], 50)
    assert all(0 < len(part) <= 50 for part in parts)
    assert len(parts) >= 4
    # Quebra em espaço: nenhuma palavra é partida ao meio.
    assert all(word in {"palavra", "fim."} for part in parts for word in part.split())
    assert normalized(parts) == normalized([sentence])


def test_unbreakable_word_longer_than_limit_does_not_loop_forever_or_return_empty_parts():
    parts = split_text(["x" * 25], 10)
    assert all(part for part in parts)
    assert "".join(parts).replace(" ", "") == "x" * 25


@pytest.mark.parametrize("max_chars", [30, 60, 120, 500])
def test_invariants_hold_for_several_limits(max_chars):
    paragraphs = [
        "Olá, ouvintes do TechCast! Esta semana teve muita coisa. Vamos lá?",
        "A Apple lançou um aparelho 🚀 novo; o preço é de R$ 9.999,00 e a bateria dura muito.",
        "Uma frase sem pontuação final mas bem comprida para forçar a quebra por espaço",
        "Fim.",
    ]
    parts = split_text(paragraphs, max_chars)
    assert parts
    assert all(part.strip() for part in parts)
    assert all(len(part) <= max_chars for part in parts)
    assert " ".join(parts) == normalized(paragraphs)


def test_whitespace_is_normalized():
    parts = split_text(["Uma   frase\ncom   espaços.", "  Outra  frase.  "], 100)
    assert " ".join(parts) == "Uma frase com espaços. Outra frase."


def test_recorded_script_scale():
    # ~2.000 palavras em parágrafos de ~100: com 3.000 caracteres sai um punhado de partes.
    sentence = "Esta é uma frase de exemplo com tamanho razoável para o teste. "
    paragraphs = [sentence * 10 for _ in range(20)]
    parts = split_text(paragraphs, 3000)
    assert all(len(part) <= 3000 for part in parts)
    assert len(parts) < 20
    assert " ".join(parts) == normalized(paragraphs)


def test_word_longer_than_limit_is_cut_into_pieces_within_limit():
    parts = split_text(["abc " + "x" * 25 + " fim."], 10)
    assert all(0 < len(part) <= 10 for part in parts)
    # Só espaços (de junção) podem aparecer; os caracteres e a ordem se preservam.
    assert "".join(parts).replace(" ", "") == "abc" + "x" * 25 + "fim."
    assert sum(part.count("x") for part in parts) == 25
