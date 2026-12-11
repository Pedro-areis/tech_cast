"""Pré-filtro sem LLM (ADR 0007): reduz a semana inteira a `max_items` candidatas.

A curadoria do LLM tem um limite de entrada (~40 mil tokens). Este filtro escolhe, por
regras simples e determinísticas, o que entra nela:

1. **cobertura:** quantos OUTROS veículos publicaram algo parecido (um fato noticiado por
   vários veículos é provavelmente importante);
2. **cota por veículo:** nenhum veículo domina a lista; o que um veículo pequeno não usa
   da cota é redistribuído aos demais;
3. dentro de cada veículo: mais cobertura, depois mais recente, depois menor id.
"""

from collections import Counter, defaultdict

from techcast.db.base import as_utc
from techcast.news.dedup import normalize_title
from techcast.news.models import NewsItem

MIN_WORD_LENGTH = 4


def _words(title: str) -> frozenset[str]:
    return frozenset(w for w in normalize_title(title).split() if len(w) >= MIN_WORD_LENGTH)


def coverage_by_item(items: list[NewsItem], threshold: float) -> dict[int, int]:
    """Para cada notícia (índice na lista), o nº de outros veículos com título parecido
    (Jaccard das palavras com 4+ letras >= `threshold`).

    Usa um índice invertido (palavra -> notícias): só se comparam títulos que dividem ao
    menos uma palavra, e a interseção sai da contagem de palavras em comum. Evita o
    O(n²) de comparar todos os pares.
    """
    words = [_words(item.title) for item in items]
    index: dict[str, list[int]] = defaultdict(list)
    for i, item_words in enumerate(words):
        for word in item_words:
            index[word].append(i)

    coverage: dict[int, int] = {}
    for i, item_words in enumerate(words):
        if not item_words:
            coverage[i] = 0
            continue
        shared: Counter[int] = Counter()
        for word in item_words:
            shared.update(index[word])
        outlets = set()
        for j, common in shared.items():
            if items[j].source_name == items[i].source_name:
                continue
            if common / (len(item_words) + len(words[j]) - common) >= threshold:
                outlets.add(items[j].source_name)
        coverage[i] = len(outlets)
    return coverage


def _quotas(sizes: dict[str, int], max_items: int) -> dict[str, int]:
    """Quantos itens cada veículo leva. Veículos pequenos (menos itens que a cota)
    entram inteiros, e a sobra é dividida entre os maiores."""
    quotas: dict[str, int] = {}
    remaining = max_items
    pending = sorted(sizes, key=lambda name: (sizes[name], name))
    for position, name in enumerate(pending):
        share = remaining // (len(pending) - position)
        quotas[name] = min(sizes[name], share)
        remaining -= quotas[name]
    # Resto da divisão inteira: uma vaga extra por veículo que ainda tem itens, em ordem
    # alfabética (determinístico), até completar.
    while remaining > 0:
        gave = False
        for name in sorted(sizes):
            if remaining > 0 and quotas[name] < sizes[name]:
                quotas[name] += 1
                remaining -= 1
                gave = True
        if not gave:
            break
    return quotas


def select_candidates(
    items: list[NewsItem], max_items: int, coverage_threshold: float = 0.5
) -> list[NewsItem]:
    """Devolve no máximo `max_items` notícias, de forma determinística (a ordem da
    entrada não importa). Se já cabem todas, devolve todas."""
    if len(items) <= max_items:
        return sorted(items, key=lambda i: (as_utc(i.published_at), i.id))

    coverage = coverage_by_item(items, coverage_threshold)
    by_source: dict[str, list[int]] = defaultdict(list)
    for position, item in enumerate(items):
        by_source[item.source_name].append(position)

    quotas = _quotas({name: len(pos) for name, pos in by_source.items()}, max_items)
    selected: list[NewsItem] = []
    for name, positions in by_source.items():
        ranked = sorted(
            positions,
            # Mais coberta primeiro; depois a mais recente (data negada via timestamp); id.
            key=lambda p: (-coverage[p], -as_utc(items[p].published_at).timestamp(), items[p].id),
        )
        selected.extend(items[p] for p in ranked[: quotas[name]])
    return sorted(selected, key=lambda i: (as_utc(i.published_at), i.id))
