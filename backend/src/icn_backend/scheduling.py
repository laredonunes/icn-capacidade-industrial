"""Agenda: janelas semanais de disponibilidade e horários livres.

Reservas usam blocos de 30 minutos, no fuso de São Paulo.
"""

from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from math import ceil
from zoneinfo import ZoneInfo

from icn_backend.models import Reservation, Slot, Window

TZ = ZoneInfo("America/Sao_Paulo")
STEP = timedelta(minutes=30)
MAX_DURATION = timedelta(hours=24)


class ScheduleError(ValueError):
    pass


def _minutes(hhmm: str) -> int:
    hours, minutes = hhmm.split(":")
    return int(hours) * 60 + int(minutes)


def _inside_windows(step_start: datetime, windows: list[Window]) -> bool:
    local = step_start.astimezone(TZ)
    minute = local.hour * 60 + local.minute
    return any(
        w.weekday == local.weekday() and _minutes(w.start) <= minute and minute + 30 <= _minutes(w.end)
        for w in windows
    )


def _steps(start: datetime, end: datetime) -> Iterable[datetime]:
    current = start
    while current < end:
        yield current
        current += STEP


def validate_slot(start: datetime, end: datetime, windows: list[Window], now: datetime) -> None:
    if start.tzinfo is None or end.tzinfo is None:
        raise ScheduleError("informe início e fim com fuso horário (ISO 8601)")
    if end <= start:
        raise ScheduleError("o fim deve ser depois do início")
    if end - start > MAX_DURATION:
        raise ScheduleError("reservas de no máximo 24 horas")
    for moment in (start, end):
        if moment.astimezone(TZ).minute % 30 or moment.second or moment.microsecond:
            raise ScheduleError("use horários em blocos de 30 minutos (ex.: 14:00, 14:30)")
    if start < now - timedelta(minutes=1):
        raise ScheduleError("o horário já passou")
    if not windows:
        raise ScheduleError("a impressora não tem agenda disponível")
    for step in _steps(start, end):
        if not _inside_windows(step, windows):
            local = step.astimezone(TZ).strftime("%d/%m %H:%M")
            raise ScheduleError(f"a impressora não atende em {local}")


def overlaps(start: datetime, end: datetime, reservations: Iterable[Reservation]) -> Reservation | None:
    for r in reservations:
        if r.start < end and start < r.end:
            return r
    return None


def cost(price_per_hour: int, start: datetime, end: datetime) -> int:
    minutes = (end - start).total_seconds() / 60
    return ceil(price_per_hour * minutes / 60)


def free_slots(day: date, windows: list[Window], taken: list[Reservation], now: datetime) -> list[Slot]:
    """Blocos de 30 min livres num dia (data local de São Paulo)."""
    day_start = datetime.combine(day, time(0, 0), tzinfo=TZ)
    slots: list[Slot] = []
    for i in range(48):
        start = (day_start + i * STEP).astimezone(UTC)
        end = start + STEP
        if start < now or not _inside_windows(start, windows) or overlaps(start, end, taken):
            continue
        slots.append(Slot(start=start, end=end))
    return slots
