"""Auxiliares dos testes da Fase 6."""

from datetime import UTC, datetime


def utc(value: datetime) -> datetime:
    """O SQLite devolve datas sem fuso; trata como UTC para comparar com datas aware."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
