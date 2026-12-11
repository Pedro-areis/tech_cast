"""Texto falado e divisão em partes para o TTS (RF16)."""

import re

from techcast.content.schemas import Script

# Fim de frase: . ! ? … seguido de espaço. O lookbehind mantém a pontuação na frase.
_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")


def speech_paragraphs(script: Script) -> list[str]:
    """O `text` de cada seção, na ordem. Os títulos (`heading`) não são lidos."""
    return [section.text for section in script.sections]


def split_text(paragraphs: list[str], max_chars: int) -> list[str]:
    """Junta os parágrafos em partes de até `max_chars`, cortando onde dói menos:
    entre parágrafos; se um parágrafo não cabe, entre frases; se uma frase não cabe,
    no último espaço antes do limite."""
    units: list[str] = []
    for paragraph in paragraphs:
        text = " ".join(paragraph.split())
        if not text:
            continue
        if len(text) <= max_chars:
            units.append(text)
            continue
        for sentence in _SENTENCE_END.split(text):
            units.extend(_break_long(sentence, max_chars))

    parts: list[str] = []
    current = ""
    for unit in units:
        if current and len(current) + 1 + len(unit) <= max_chars:
            current = f"{current} {unit}"
        else:
            if current:
                parts.append(current)
            current = unit
    if current:
        parts.append(current)
    return parts


def _break_long(sentence: str, max_chars: int) -> list[str]:
    pieces: list[str] = []
    rest = sentence
    while len(rest) > max_chars:
        cut = rest.rfind(" ", 0, max_chars + 1)
        if cut <= 0:
            # Palavra maior que o limite: corta a própria palavra em pedaços. O corte não
            # está num espaço, então a junção com " " insere um espaço no meio da palavra
            # (exceção ao invariante de junção, registrada no contrato da spec).
            word_end = rest.find(" ")
            word = rest if word_end == -1 else rest[:word_end]
            if len(word) <= max_chars:  # não deveria ocorrer; evita laço infinito
                word = rest[:max_chars]
            pieces.extend(word[i : i + max_chars] for i in range(0, len(word), max_chars))
            rest = rest[len(word) + 1 :]
        else:
            pieces.append(rest[:cut])
            rest = rest[cut + 1 :]
    if rest:
        pieces.append(rest)
    return pieces
