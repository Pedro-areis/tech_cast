"""Prompts da curadoria (chamada 1) e do roteiro (chamada 2), em português.

Ficam separados da lógica (`generation.py`) para que ajustes editoriais mexam só aqui.
Os textos partem do spike da Fase 1 (`spikes/gemini_script.py`) e incorporam o que o
dono pediu depois dele: pautas técnicas e de cultura tech, pautas sem misturar fatos
diferentes, rumor marcado como rumor e uma regra para vida pessoal.

O formato do JSON não é descrito aqui: vai no `responseJsonSchema` da chamada, gerado
dos modelos Pydantic de `schemas.py`.
"""

from collections.abc import Sequence
from datetime import datetime, timedelta

from techcast.content.schemas import CuratedStory, SourceItem

PODCAST_NAME = "TechCast"

_AUDIENCE = (
    "O público são pessoas que trabalham com tecnologia ou se interessam muito por ela, "
    "no Brasil. O episódio deve ser técnico o bastante para quem é da área, mas leve e "
    "agradável de ouvir."
)

_PORTUGUESE_MONTHS = (
    "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro"
).split()


def format_period(start: datetime, end: datetime) -> str:
    """Ex.: "de 23 a 29 de novembro de 2026", com `end` exclusivo (o período é `[start, end)`)."""
    last = end - timedelta(seconds=1)
    first_month = _PORTUGUESE_MONTHS[start.month - 1]
    last_month = _PORTUGUESE_MONTHS[last.month - 1]
    if (start.year, start.month) == (last.year, last.month):
        return f"de {start.day} a {last.day} de {last_month} de {last.year}"
    if start.year == last.year:
        return f"de {start.day} de {first_month} a {last.day} de {last_month} de {last.year}"
    return (
        f"de {start.day} de {first_month} de {start.year} "
        f"a {last.day} de {last_month} de {last.year}"
    )


def _item_line(item: SourceItem) -> str:
    date = item.published_at.date().isoformat()
    return f"[{item.id}] ({item.source_name}, {date}) {item.title} :: {item.summary}"


def curation_prompt(items: Sequence[SourceItem]) -> str:
    rules = "\n".join(
        [
            "- Agrupe numa mesma pauta as notícias sobre o MESMO fato (vários veículos "
            "cobrindo o mesmo anúncio, por exemplo). Não junte fatos diferentes só por "
            "serem do mesmo tema ou da mesma empresa: um lançamento de jogo e o preço de "
            "um console são pautas separadas.",
            "- Descarte reviews, ofertas e promoções, guias de 'como fazer', listas de "
            "produtos e textos de opinião.",
            "- Escolha de 6 a 10 pautas, das mais relevantes para esse público. Numa semana "
            "fraca, escolha menos: é melhor uma pauta a menos do que uma irrelevante.",
            "- Se houver material, inclua 1 ou 2 pautas de desenvolvimento de software, "
            "arquitetura ou infraestrutura, e 1 ou 2 de cultura e entretenimento tech "
            "(games, cinema e séries, redes sociais, casos envolvendo empresas e figuras "
            "conhecidas do setor).",
            "- Prefira fatos cobertos por mais de um veículo e com impacto para quem está "
            "no Brasil.",
            "- Vida pessoal de figuras públicas só entra quando afeta diretamente uma "
            "empresa, um produto ou o mercado. Nada de fofoca.",
            "- Marque is_rumor = true quando a pauta depender de vazamento, rumor, fonte "
            "anônima ou informação que a própria notícia diz não estar confirmada.",
            "- Dê a cada pauta um título curto em português e uma categoria.",
            "- Use apenas ids da lista, e cada id em no máximo uma pauta.",
        ]
    )
    return (
        f"Você é o curador do {PODCAST_NAME}, um podcast semanal de notícias de tecnologia "
        f"em português do Brasil. {_AUDIENCE}\n\n"
        "Abaixo estão as notícias da semana, uma por linha, no formato "
        "[id] (veículo, data) título :: resumo. Escolha as pautas do episódio.\n\n"
        f"Regras:\n{rules}\n\n"
        "Notícias:\n" + "\n".join(_item_line(item) for item in items)
    )


def script_prompt(
    stories: Sequence[CuratedStory],
    items_by_id: dict[int, SourceItem],
    *,
    period: str,
    min_words: int,
    max_words: int,
) -> str:
    blocks = []
    for number, story in enumerate(stories, start=1):
        rumor = " [RUMOR]" if story.is_rumor else ""
        sources = "\n".join(f"  - {_item_line(items_by_id[i])}" for i in story.item_ids)
        blocks.append(f"PAUTA {number}{rumor} ({story.category}): {story.title}\n{sources}")

    rules = "\n".join(
        [
            f"- Entre {min_words} e {max_words} palavras no total, em texto corrido para ser "
            "lido em voz alta: sem listas, sem markdown, sem emojis, sem URLs. Escreva "
            "números, siglas e nomes estrangeiros de um jeito natural de falar.",
            "- A primeira seção é a abertura (kind = opening): cumprimente, diga o nome do "
            "podcast e o período, e adiante as pautas do episódio.",
            "- Depois, as seções das pautas (kind = story), uma por pauta, ou uma para duas "
            "pautas muito ligadas, com transições naturais entre elas. Em story_numbers, "
            "os números das pautas tratadas na seção. Todas as pautas precisam aparecer.",
            "- A última seção é o encerramento (kind = closing): resuma em uma ou duas "
            "frases e se despeça. Abertura e encerramento ficam com story_numbers vazio.",
            "- Cite no texto o veículo de cada informação (ex.: 'segundo o Tecnoblog', "
            "'o The Verge apurou').",
            "- Nas pautas marcadas [RUMOR], e em qualquer informação não confirmada, deixe "
            "claro para o ouvinte que se trata de rumor ou especulação.",
            "- Use APENAS as informações das notícias abaixo. Não invente fatos, números ou "
            "declarações. Explique com as suas palavras: não copie frases das matérias.",
            "- Um único apresentador, tom conversado e claro, sem exagero nem sensacionalismo.",
            "- O título do episódio resume os destaques da semana, sem número de episódio.",
        ]
    )
    return (
        f"Você é o roteirista do {PODCAST_NAME}, um podcast semanal de notícias de "
        f"tecnologia em português do Brasil. {_AUDIENCE}\n\n"
        f"Escreva o roteiro do episódio da semana {period}, com base nas pautas abaixo, "
        "na ordem que achar melhor para a narrativa.\n\n"
        f"Regras:\n{rules}\n\n" + "\n\n".join(blocks)
    )


def retry_note(problems: Sequence[str]) -> str:
    """Anexado ao prompt numa nova tentativa: diz ao modelo o que foi recusado."""
    listed = "\n".join(f"- {problem}" for problem in problems)
    return (
        "\n\nATENÇÃO: a sua resposta anterior foi recusada pelos motivos abaixo. "
        f"Responda de novo, completa, corrigindo-os:\n{listed}"
    )
