from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from techcast.db.base import Base, utc_now

if TYPE_CHECKING:
    from techcast.episodes.models import EpisodeNewsItem


class NewsItem(Base):
    """Uma notícia coletada de uma fonte (RF05).

    A `url` é a URL canônica (sem `utm_*`, sem fragmento, host em minúsculas) e é
    única: a mesma notícia coletada em duas semanas vira uma linha só, e é isso que
    permite a mesma notícia aparecer em mais de um episódio.
    """

    __tablename__ = "news_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(500))
    url: Mapped[str] = mapped_column(String(2048), unique=True)
    source_name: Mapped[str] = mapped_column(String(120))  # o veículo
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # em UTC
    summary: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str | None] = mapped_column(String(60))  # preenchida na curadoria
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    episode_links: Mapped[list[EpisodeNewsItem]] = relationship(back_populates="news_item")
