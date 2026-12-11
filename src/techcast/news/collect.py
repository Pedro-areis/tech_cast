"""Coleta diária de notícias (ADR 0007).

A coleta roda toda noite e acumula as notícias da semana em `news_items`; assim o
episódio de segunda não depende de uma única busca na hora.
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session, sessionmaker

from techcast.news.models import NewsItem
from techcast.news.sources import NewsSource

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CollectResult:
    fetched: int  # itens devolvidos pela fonte
    new: int  # linhas novas em news_items


def collect_news(
    session: Session, source: NewsSource, start: datetime, end: datetime
) -> CollectResult:
    """Busca `[start, end)` na fonte e grava o que ainda não existe (por URL canônica).

    Uma URL já gravada não é duplicada nem sobrescrita: a primeira coleta vence. Faz
    `flush` (os dados ficam visíveis na sessão), mas não `commit`: quem chama decide.
    """
    items = source.fetch(start, end)
    insert = _insert_ignoring_duplicates(session)
    new = 0
    for item in items:
        values = {
            "title": item.title,
            "url": item.url,
            "source_name": item.source_name,
            "published_at": item.published_at,
            "summary": item.summary,
        }
        if insert is not None:
            # `INSERT ... ON CONFLICT (url) DO NOTHING`: o próprio banco ignora a URL que já
            # existe, mesmo que outra sessão a tenha gravado há um instante (sem corrida
            # entre "consultar" e "inserir"). `rowcount` é 0 quando ignorou.
            result = session.execute(
                insert.values(**values).on_conflict_do_nothing(index_elements=["url"])
            )
            new += result.rowcount
        elif not session.scalar(select(NewsItem.id).where(NewsItem.url == item.url)):
            session.add(NewsItem(**values))
            session.flush()
            new += 1
    session.flush()
    return CollectResult(fetched=len(items), new=new)


def _insert_ignoring_duplicates(session: Session):
    """`insert()` do dialeto (SQLite ou PostgreSQL), que tem `on_conflict_do_nothing`."""
    dialect = session.get_bind().dialect.name
    if dialect == "sqlite":
        return sqlite.insert(NewsItem)
    if dialect == "postgresql":
        return postgresql.insert(NewsItem)
    return None


def run_collection_job(
    session_factory: sessionmaker, source: NewsSource, now: datetime, days: int = 7
) -> CollectResult:
    """Job diário: coleta os `days` dias anteriores a `now` e faz commit.

    Uma exceção (fonte fora do ar, banco travado) vira log ERROR e não sobe: o agendador
    não pode morrer por causa de uma coleta. Nesse caso devolve `CollectResult(0, 0)`.
    """
    try:
        with session_factory() as session:
            result = collect_news(session, source, now - timedelta(days=days), now)
            session.commit()
    except Exception:
        logger.exception("coleta diária falhou")
        return CollectResult(fetched=0, new=0)
    logger.info("coleta diária concluída", extra={"fetched": result.fetched, "new": result.new})
    return result
