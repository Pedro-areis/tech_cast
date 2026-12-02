from __future__ import annotations

import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from techcast.db.base import Base, str_enum, utc_now

if TYPE_CHECKING:
    from techcast.episodes.models import Delivery


class UserChannel(enum.StrEnum):
    """Canal de entrega do usuário. Um canal novo (ex.: e-mail) entra aqui e numa
    migration que atualiza a `CHECK` da coluna."""

    TELEGRAM = "telegram"


class User(Base):
    """Quem recebe o episódio (RF01, RF02, RF03).

    `email` e `channel_address` (chat ID) são dados pessoais: nunca vão para logs
    nem para páginas públicas.
    """

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254), unique=True)
    channel: Mapped[UserChannel] = mapped_column(
        str_enum(UserChannel, "user_channel"), default=UserChannel.TELEGRAM
    )
    # Chat ID do Telegram. Fica vazio até o usuário abrir o link `t.me/<bot>?start=<token>`.
    channel_address: Mapped[str | None] = mapped_column(String(64))
    # Token do link de convite (RF03). Único; apagado depois do vínculo.
    link_token: Mapped[str | None] = mapped_column(String(64), unique=True)
    is_paused: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    deliveries: Mapped[list[Delivery]] = relationship(back_populates="user")
