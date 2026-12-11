"""Etapa `scripting` de um episódio: lê as notícias vinculadas, gera o roteiro e grava
o resultado (RF14).

Pré-condições: o episódio está em `scripting` e a pesquisa já vinculou as notícias a
ele (`EpisodeNewsItem` com `story_id` vazio). Quem faz isso é o pipeline (Fase 6).

`run_scripting` termina sempre num estado coerente:
- **sucesso:** grava roteiro, pautas e o vínculo de cada notícia com a sua pauta, e
  avança o episódio para `synthesizing`;
- **falha** (resposta inválida depois das tentativas ou LLM fora do ar): marca o
  episódio como `failed` em `scripting`, com o erro, e não grava nada do roteiro.

Como as funções de `episodes/state.py`, esta não faz `commit`: só altera os objetos da
sessão. O pipeline decide quando gravar (antes e depois de cada etapa).
"""

import logging

from sqlalchemy.orm import object_session

from techcast.content.generation import (
    GenerationOptions,
    GenerationResult,
    ScriptGenerationError,
    generate,
)
from techcast.content.llm import LLMError, LLMProvider
from techcast.content.schemas import SourceItem
from techcast.episodes import state
from techcast.episodes.models import Episode, EpisodeNewsItem, EpisodeStatus, Story

logger = logging.getLogger(__name__)

STAGE = "scripting"


def run_scripting(
    episode: Episode, llm: LLMProvider, options: GenerationOptions | None = None
) -> bool:
    """Executa a etapa. Devolve `True` se o roteiro foi gravado, `False` se falhou."""
    if episode.status is not EpisodeStatus.SCRIPTING:
        raise state.InvalidTransitionError(episode, "gerar roteiro de")
    log_extra = {"episode_id": episode.id, "stage": STAGE}
    items, links = build_source_items(episode)
    try:
        result = generate(
            items,
            llm,
            period_start=episode.period_start,
            period_end=episode.period_end,
            options=options,
            log_extra=log_extra,
        )
    except (ScriptGenerationError, LLMError) as exc:
        logger.error(
            "etapa falhou",
            extra={**log_extra, "error_type": type(exc).__name__, "error": str(exc)[:500]},
        )
        state.fail(episode, f"{type(exc).__name__}: {exc}")
        return False

    save_script(episode, result, links)
    state.advance(episode)
    logger.info(
        "etapa concluída",
        extra={
            **log_extra,
            "stories": len(result.stories),
            "words": result.script.word_count,
            "llm_calls": len(result.responses),
            "input_tokens": result.input_tokens,
            "output_tokens": result.output_tokens,
        },
    )
    return True


def build_source_items(
    episode: Episode,
) -> tuple[list[SourceItem], dict[int, EpisodeNewsItem]]:
    """Numera as notícias do episódio (1, 2, 3..., em ordem de publicação) para o
    prompt, e devolve o mapa do número local para o vínculo `EpisodeNewsItem`."""
    links = sorted(
        episode.news_links, key=lambda link: (link.news_item.published_at, link.news_item_id)
    )
    items: list[SourceItem] = []
    by_local_id: dict[int, EpisodeNewsItem] = {}
    for local_id, link in enumerate(links, start=1):
        news = link.news_item
        items.append(
            SourceItem(
                id=local_id,
                title=news.title,
                source_name=news.source_name,
                published_at=news.published_at,
                summary=news.summary,
            )
        )
        by_local_id[local_id] = link
    return items, by_local_id


def save_script(
    episode: Episode, result: GenerationResult, links: dict[int, EpisodeNewsItem]
) -> None:
    """Grava o roteiro (JSON), as pautas e, em cada notícia usada, a sua pauta.

    Substitui o que houver de uma execução anterior: reprocessar a etapa não deixa
    pautas antigas para trás.
    """
    for link in episode.news_links:
        link.story = None
    # `delete-orphan`: tirar a pauta da lista apaga a linha. O flush aplica os DELETEs
    # antes dos INSERTs das pautas novas; sem ele, o UNIQUE (episódio, posição) poderia
    # ver a pauta nova e a antiga com a mesma posição ao mesmo tempo.
    episode.stories.clear()
    session = object_session(episode)
    if session is not None:
        session.flush()

    for position, curated in enumerate(result.stories, start=1):
        story = Story(
            position=position,
            title=curated.title,
            category=curated.category.value,
            is_rumor=curated.is_rumor,
        )
        episode.stories.append(story)
        for local_id in curated.item_ids:
            link = links[local_id]
            link.story = story
            link.news_item.category = curated.category.value
    episode.script = result.script.model_dump(mode="json")
