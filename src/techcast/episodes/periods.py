"""Período de um episódio agendado (RF21, RF22)."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo


def scheduled_period(now: datetime, tz: str) -> tuple[datetime, datetime, str]:
    """Devolve `(início, fim, period_key)` do episódio agendado para `now`.

    O período `[início, fim)` são os 7 dias anteriores a `now`, contados no relógio do
    fuso `tz` e devolvidos em UTC (como o banco guarda). A `period_key` é a semana ISO
    do fim, também no fuso local: domingo 22h em São Paulo ainda é a semana anterior,
    mesmo que em UTC já seja segunda.
    """
    if now.tzinfo is None:
        raise ValueError("`now` precisa ter fuso horário")
    end_local = now.astimezone(ZoneInfo(tz))
    # Com o mesmo `tzinfo`, a subtração de um timedelta é no relógio de parede: 7 dias
    # atrás continua sendo "a mesma hora", mesmo atravessando uma mudança de horário.
    start_local = end_local - timedelta(days=7)
    year, week, _ = end_local.isocalendar()
    return start_local.astimezone(UTC), end_local.astimezone(UTC), f"{year}-W{week:02d}"
