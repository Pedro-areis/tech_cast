"""Etapa `researching`: reúne as notícias do período e as liga ao episódio (RF04 a RF06).

Como as outras etapas, não faz commit: o pipeline decide quando gravar. Em falha, marca o
episódio como `failed` em `researching`.
"""

import logging
from dataclasses import dataclass
from typing import Self

from sqlalchemy import select
from sqlalchemy.orm import object_session

from techcast.config import Settings
from techcast.db.base import as_utc
from techcast.episodes import state
from techcast.episodes.models import Episode, EpisodeNewsItem, EpisodeStatus
from techcast.news.collect import CollectResult, collect_news
from techcast.news.models import NewsItem
from techcast.news.prefilter import select_candidates
from techcast.news.sources import NewsSource

logger = logging.getLogger(__name__)

STAGE = "researching"


@dataclass(frozen=True)
class ResearchOptions:
    max_items: int = 450
    coverage_threshold: float = 0.5

    @classmethod
    def from_settings(cls, settings: Settings) -> Self:
        return cls(
            max_items=settings.news_max_items,
            coverage_threshold=settings.news_coverage_threshold,
        )


def run_research(
    episode: Episode, source: NewsSource, options: ResearchOptions | None = None
) -> bool:
    """Executa a etapa. Devolve `True` se há candidatas ligadas, `False` se falhou."""
    if episode.status is not EpisodeStatus.RESEARCHING:
        raise state.InvalidTransitionError(episode, "pesquisar notícias de")
    options = options or ResearchOptions()
    session = object_session(episode)
    if session is None:
        raise RuntimeError("o episódio precisa estar numa sessão para pesquisar")
    log_extra = {"episode_id": episode.id, "stage": STAGE}
    # O SQLite devolve as datas sem fuso; a fonte exige datas com fuso.
    start, end = as_utc(episode.period_start), as_utc(episode.period_end)

    # 1. Última coleta. Se a fonte falhar, segue com o que a coleta diária já acumulou.
    try:
        collected = collect_news(session, source, start, end)
    except Exception as exc:
        logger.warning(
            "coleta da fonte falhou; seguindo com as notícias já gravadas",
            extra={**log_extra, "error_type": type(exc).__name__, "error": str(exc)[:300]},
        )
        collected = CollectResult(fetched=0, new=0)

    # 2. Notícias do período e pré-filtro.
    in_period = list(
        session.scalars(
            select(NewsItem).where(NewsItem.published_at >= start, NewsItem.published_at < end)
        )
    )
    candidates = select_candidates(in_period, options.max_items, options.coverage_threshold)

    # 3. Reprocessamento: troca os vínculos antigos pelos novos.
    episode.news_links.clear()  # `delete-orphan` apaga as linhas antigas
    session.flush()

    if not candidates:
        logger.error("nenhuma notícia no período", extra=log_extra)
        state.fail(episode, "nenhuma notícia no período")
        return False

    for item in candidates:
        episode.news_links.append(EpisodeNewsItem(news_item=item))
    state.advance(episode)
    logger.info(
        "etapa concluída",
        extra={
            **log_extra,
            "fetched": collected.fetched,
            "new": collected.new,
            "in_period": len(in_period),
            "selected": len(candidates),
        },
    )
    return True
