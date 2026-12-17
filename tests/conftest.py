from collections.abc import Iterator

import pytest
from sqlalchemy.orm import Session, sessionmaker

from techcast.db import models  # noqa: F401  (registra as tabelas no metadata)
from techcast.db.base import Base
from techcast.db.session import make_engine


@pytest.fixture
def session() -> Iterator[Session]:
    """Sessão sobre um SQLite em memória, criado e descartado a cada teste (ADR 0001).

    `create_all` cria as tabelas direto dos modelos, sem passar pelas migrations; a
    coerência entre modelos e migrations é checada à parte (`alembic check`).
    """
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


@pytest.fixture(autouse=True)
def _scheduler_off(monkeypatch):
    """Nenhum teste liga o APScheduler de verdade (Fase 6): `SCHEDULER_ENABLED=false`."""
    monkeypatch.setenv("SCHEDULER_ENABLED", "false")
    from techcast.config import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def session_factory(tmp_path) -> Iterator[sessionmaker]:
    """Fábrica de sessões sobre um SQLite em arquivo (a Fase 6 usa threads e várias
    sessões ao mesmo tempo; o SQLite em memória é por conexão e não serve)."""
    engine = make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, expire_on_commit=False)
    engine.dispose()
