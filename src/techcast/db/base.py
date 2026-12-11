from datetime import UTC, datetime

from sqlalchemy import Enum as SAEnum
from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

# Convenção de nomes das constraints (índices, UNIQUE, CHECK, chaves estrangeiras
# e primárias). Sem ela, o SQLAlchemy cria constraints anônimas, e o Alembic não
# consegue remover ou alterar uma constraint anônima no modo batch do SQLite
# (ADR 0001). Com a convenção, o nome é previsível: `uq_users_email`, etc.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Classe-mãe de todos os modelos ORM. Guarda o `metadata` (o catálogo de
    tabelas) que o Alembic compara com o banco para gerar migrations."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def utc_now() -> datetime:
    """Data e hora atuais em UTC, usada como valor padrão das colunas de data."""
    return datetime.now(UTC)


def str_enum(enum_cls: type, name: str) -> SAEnum:
    """Coluna de enum guardada como texto (`VARCHAR`) com uma `CHECK` no banco.

    - `native_enum=False`: o SQLite não tem tipo enum; o mesmo código serve ao Postgres.
    - `create_constraint=True`: cria a `CHECK (coluna IN (...))`, para o banco recusar
      um valor que não existe no enum mesmo se alguém escrever direto nele.
    - `values_callable`: grava o *valor* do membro (`"scripting"`), não o nome
      (`"SCRIPTING"`), que é o padrão do SQLAlchemy.
    """
    return SAEnum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        values_callable=lambda e: [member.value for member in e],
    )


def as_utc(value: datetime) -> datetime:
    """Trata uma data sem fuso como UTC. O SQLite devolve as colunas `DateTime` sem
    fuso (ele não guarda esse dado), mas tudo o que gravamos está em UTC."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
