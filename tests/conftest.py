from collections.abc import Iterator

import pytest
from sqlalchemy.orm import Session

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
