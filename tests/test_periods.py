"""`scheduled_period` (`episodes/periods.py`): janela de 7 dias e semana ISO (RF21, RF22)."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from tests.lazy import lazy

periods = lazy("techcast.episodes.periods")
SP = "America/Sao_Paulo"


def test_monday_6am_in_sao_paulo_returns_previous_7_days_in_utc():
    now = datetime(2026, 11, 16, 6, 0, tzinfo=ZoneInfo(SP))

    start, end, key = periods.scheduled_period(now, SP)

    assert start == datetime(2026, 11, 9, 9, 0, tzinfo=UTC)
    assert end == datetime(2026, 11, 16, 9, 0, tzinfo=UTC)
    assert start.utcoffset() == timedelta(0)
    assert end.utcoffset() == timedelta(0)
    assert key == "2026-W47"


def test_now_given_in_utc_gives_same_result():
    now = datetime(2026, 11, 16, 9, 0, tzinfo=UTC)  # mesma hora, outro fuso

    start, end, key = periods.scheduled_period(now, SP)

    assert (start, end, key) == (
        datetime(2026, 11, 9, 9, 0, tzinfo=UTC),
        datetime(2026, 11, 16, 9, 0, tzinfo=UTC),
        "2026-W47",
    )


def test_week_is_taken_in_the_local_timezone():
    # Domingo 22h em São Paulo já é segunda 01h em UTC: vale o fuso local (W46, não W47).
    now = datetime(2026, 11, 16, 1, 0, tzinfo=UTC)

    _start, _end, key = periods.scheduled_period(now, SP)

    assert key == "2026-W46"


def test_year_end_week_53():
    now = datetime(2026, 12, 28, 6, 0, tzinfo=ZoneInfo(SP))

    _start, end, key = periods.scheduled_period(now, SP)

    assert key == "2026-W53"
    assert end == datetime(2026, 12, 28, 9, 0, tzinfo=UTC)


def test_year_start_week_1():
    now = datetime(2027, 1, 4, 6, 0, tzinfo=ZoneInfo(SP))

    start, _end, key = periods.scheduled_period(now, SP)

    assert key == "2027-W01"
    assert start == datetime(2026, 12, 28, 9, 0, tzinfo=UTC)


def test_naive_datetime_is_rejected():
    with pytest.raises(ValueError):
        periods.scheduled_period(datetime(2026, 11, 16, 6, 0), SP)
