from __future__ import annotations

import enum
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from techcast.db.base import Base, str_enum, utc_now

if TYPE_CHECKING:
    from techcast.news.models import NewsItem
    from techcast.users.models import User


class EpisodeStatus(enum.StrEnum):
    """Estado do episódio no pipeline (RF19). As transições válidas entre estes
    estados ficam na máquina de estados, em `episodes/state.py`."""

    PENDING = "pending"
    RESEARCHING = "researching"
    SCRIPTING = "scripting"
    SYNTHESIZING = "synthesizing"
    DISTRIBUTING = "distributing"
    PUBLISHED = "published"
    FAILED = "failed"


class EpisodeStage(enum.StrEnum):
    """Etapas que podem falhar. É um enum à parte de `EpisodeStatus` porque `pending`,
    `published` e `failed` não são etapas: "falhou em `published`" não faz sentido, e o
    banco rejeita esse valor em `failed_stage`."""

    RESEARCHING = "researching"
    SCRIPTING = "scripting"
    SYNTHESIZING = "synthesizing"
    DISTRIBUTING = "distributing"


class DeliveryStatus(enum.StrEnum):
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"


# `failed_stage` tem valor se, e somente se, o episódio está em `failed`. A máquina de
# estados (`episodes/state.py`) já garante isso; a CHECK faz o banco recusar um estado
# incoerente mesmo numa escrita que não passe por ela.
FAILED_STAGE_IFF_FAILED = (
    "(status = 'failed' AND failed_stage IS NOT NULL)"
    " OR (status != 'failed' AND failed_stage IS NULL)"
)


class Episode(Base):
    __tablename__ = "episodes"
    # O nome curto vira `ck_episodes_failed_stage_iff_failed` pela NAMING_CONVENTION.
    __table_args__ = (CheckConstraint(FAILED_STAGE_IFF_FAILED, name="failed_stage_iff_failed"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    # Semana ISO do fim do período (ex.: "2026-W45"). UNIQUE: uma segunda execução do
    # agendador na mesma semana falha no banco (RF22). Episódio manual deixa NULL, e o
    # UNIQUE aceita vários NULL (NULL nunca é "igual" a NULL), então manuais não bloqueiam.
    period_key: Mapped[str | None] = mapped_column(String(10), unique=True)
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[EpisodeStatus] = mapped_column(
        str_enum(EpisodeStatus, "episode_status"), default=EpisodeStatus.PENDING
    )
    # Preenchidos só quando status == failed: a etapa e o erro, para o reprocessamento
    # retomar dela (RF20).
    failed_stage: Mapped[EpisodeStage | None] = mapped_column(
        str_enum(EpisodeStage, "episode_failed_stage")
    )
    error_message: Mapped[str | None] = mapped_column(Text)
    # Roteiro completo devolvido pelo LLM, já validado (ADR 0001: coluna JSON).
    script: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    audio_path: Mapped[str | None] = mapped_column(String(512))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    # `cascade="all, delete-orphan"`: apagar o episódio apaga suas pautas, vínculos e
    # entregas. `order_by`: as pautas voltam na ordem em que aparecem no roteiro.
    stories: Mapped[list[Story]] = relationship(
        back_populates="episode", cascade="all, delete-orphan", order_by="Story.position"
    )
    news_links: Mapped[list[EpisodeNewsItem]] = relationship(
        back_populates="episode", cascade="all, delete-orphan"
    )
    deliveries: Mapped[list[Delivery]] = relationship(
        back_populates="episode", cascade="all, delete-orphan"
    )

    def __init__(self, **kwargs: Any) -> None:
        # O `default=` de `mapped_column` só é aplicado no flush (no INSERT). Sem isto,
        # um `Episode()` recém-criado teria `status = None` em memória, e a máquina de
        # estados recusaria o episódio antes de ele ir ao banco.
        kwargs.setdefault("status", EpisodeStatus.PENDING)
        super().__init__(**kwargs)


class Story(Base):
    """Pauta: um fato tratado no roteiro, ligado a uma ou mais notícias de origem.
    As notícias são as linhas de `EpisodeNewsItem` que apontam para esta pauta."""

    __tablename__ = "stories"
    __table_args__ = (
        UniqueConstraint("episode_id", "position", name="uq_stories_episode_position"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    episode_id: Mapped[int] = mapped_column(ForeignKey("episodes.id", ondelete="CASCADE"))
    position: Mapped[int]  # ordem no roteiro, a partir de 1
    title: Mapped[str] = mapped_column(String(300))
    category: Mapped[str | None] = mapped_column(String(60))
    is_rumor: Mapped[bool] = mapped_column(default=False)  # RF12

    episode: Mapped[Episode] = relationship(back_populates="stories")
    news_links: Mapped[list[EpisodeNewsItem]] = relationship(back_populates="story")


class EpisodeNewsItem(Base):
    """Uso de uma notícia num episódio: a rastreabilidade (URL, veículo e data vêm
    do `NewsItem`). É a tabela de associação entre `Episode` e `NewsItem`, que são
    muitos-para-muitos: um episódio usa várias notícias, e uma notícia pode voltar em
    outro episódio. A chave primária é composta (episódio + notícia), então a mesma
    notícia não entra duas vezes no mesmo episódio.

    `story_id` diz em qual pauta a notícia foi usada. É opcional porque a notícia é
    coletada e vinculada ao episódio (pesquisa) antes de a curadoria criar as pautas.
    """

    __tablename__ = "episode_news_items"

    episode_id: Mapped[int] = mapped_column(
        ForeignKey("episodes.id", ondelete="CASCADE"), primary_key=True
    )
    news_item_id: Mapped[int] = mapped_column(
        ForeignKey("news_items.id", ondelete="CASCADE"), primary_key=True
    )
    story_id: Mapped[int | None] = mapped_column(ForeignKey("stories.id", ondelete="SET NULL"))

    episode: Mapped[Episode] = relationship(back_populates="news_links")
    news_item: Mapped[NewsItem] = relationship(back_populates="episode_links")
    story: Mapped[Story | None] = relationship(back_populates="news_links")


class Delivery(Base):
    """Entrega de um episódio a um usuário (RF24): uma linha por par, para reenviar
    só o que falhou. O UNIQUE em (episódio, usuário) impede entregas duplicadas."""

    __tablename__ = "deliveries"
    __table_args__ = (UniqueConstraint("episode_id", "user_id", name="uq_deliveries_episode_user"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    episode_id: Mapped[int] = mapped_column(ForeignKey("episodes.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    status: Mapped[DeliveryStatus] = mapped_column(
        str_enum(DeliveryStatus, "delivery_status"), default=DeliveryStatus.PENDING
    )
    error_message: Mapped[str | None] = mapped_column(Text)
    attempted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    episode: Mapped[Episode] = relationship(back_populates="deliveries")
    user: Mapped[User] = relationship(back_populates="deliveries")
