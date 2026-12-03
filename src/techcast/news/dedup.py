"""Deduplicação das notícias coletadas (RF07, primeira parte).

Dois critérios baratos, que não precisam de LLM:

1. **Mesma URL canônica:** o mesmo link em dois feeds (ou duas vezes no mesmo feed).
2. **Títulos quase iguais:** o mesmo texto republicado com outro link (ex.: o veículo
   corrige um erro de digitação no título e o feed traz as duas versões). A comparação
   usa o `difflib` da biblioteca padrão, palavra por palavra, sem dependência nova.

O terceiro caso do RF07, o mesmo fato contado por veículos diferentes com títulos
diferentes (e em idiomas diferentes), não dá para pegar por texto: fica para a
curadoria do LLM (Fase 4), que agrupa as notícias em pautas.
"""

import re
import unicodedata
from difflib import SequenceMatcher

from techcast.news.sources import CollectedNews

# Acima disso, dois títulos são tratados como a mesma notícia. A semelhança é medida
# por palavras (e não por letras): "Apple lança iPhone" x "Apple adia iPhone" diferem
# em uma palavra inteira, o que pesa mais do que as poucas letras trocadas.
#
# O limiar é conservador de propósito. Uma duplicata que escapa custa pouco (a curadoria
# do LLM agrupa notícias do mesmo fato em pautas); uma notícia diferente descartada por
# engano some do episódio. Em títulos muito longos (15+ palavras), uma única palavra
# diferente ainda passa do limiar; é o preço de pegar as republicações.
TITLE_SIMILARITY_THRESHOLD = 0.9

_NON_WORD_RE = re.compile(r"[^\w\s]")
_SPACE_RE = re.compile(r"\s+")


def normalize_title(title: str) -> str:
    """Minúsculas, sem acentos, sem pontuação e com espaços simples."""
    decomposed = unicodedata.normalize("NFKD", title.casefold())
    without_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return _SPACE_RE.sub(" ", _NON_WORD_RE.sub(" ", without_accents)).strip()


def titles_match(a: str, b: str, threshold: float = TITLE_SIMILARITY_THRESHOLD) -> bool:
    """Diz se dois títulos já normalizados são praticamente o mesmo.

    O `SequenceMatcher` compara as listas de palavras e devolve
    `2 * palavras_em_comum / total_de_palavras`, de 0 a 1.
    """
    if a == b:
        return True
    matcher = SequenceMatcher(None, a.split(), b.split(), autojunk=False)
    # `real_quick_ratio` e `quick_ratio` são limites superiores baratos da semelhança:
    # se nem eles passam do limiar, a conta cara (`ratio`) não é feita.
    return (
        matcher.real_quick_ratio() >= threshold
        and matcher.quick_ratio() >= threshold
        and matcher.ratio() >= threshold
    )


def deduplicate(
    items: list[CollectedNews], threshold: float = TITLE_SIMILARITY_THRESHOLD
) -> list[CollectedNews]:
    """Remove as duplicatas, mantendo a publicação mais antiga de cada notícia.

    A mais antiga é, em geral, a original (quem deu a notícia primeiro). Em caso de
    empate, fica a que veio antes na lista, para o resultado ser previsível. A saída
    vem em ordem cronológica.

    A comparação de títulos é feita par a par (O(n²)). Com ~420 itens por semana são
    ~90 mil pares, quase todos descartados pelos limites baratos; leva menos de um
    segundo. Se a coleta crescer muito, dá para agrupar por palavras antes.
    """
    ordered = sorted(items, key=lambda item: item.published_at)  # `sorted` é estável
    kept: list[CollectedNews] = []
    kept_titles: list[str] = []
    seen_urls: set[str] = set()
    for item in ordered:
        if item.url in seen_urls:
            continue
        title = normalize_title(item.title)
        if title and any(titles_match(title, other, threshold) for other in kept_titles):
            continue
        kept.append(item)
        kept_titles.append(title)
        seen_urls.add(item.url)
    return kept
