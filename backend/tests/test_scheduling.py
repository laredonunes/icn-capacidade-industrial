from datetime import UTC, date, datetime

import pytest

from icn_backend.models import Window
from icn_backend.scheduling import ScheduleError, cost, free_slots, validate_slot

NOW = datetime(2026, 11, 16, 13, 0, tzinfo=UTC)  # segunda 10:00 SP
MON = [Window(weekday=0, start="08:00", end="12:00"), Window(weekday=0, start="13:00", end="18:00")]


def sp(hhmm: str, day: int = 16) -> datetime:
    return datetime.fromisoformat(f"2026-11-{day:02d}T{hhmm}:00-03:00")


def test_valid_slot():
    validate_slot(sp("13:00"), sp("15:30"), MON, NOW)


@pytest.mark.parametrize(
    ("start", "end", "message"),
    [
        (sp("11:30"), sp("13:30"), "não atende"),  # atravessa o intervalo de almoço
        (sp("17:00"), sp("18:30"), "não atende"),
        (sp("14:00"), sp("14:00"), "depois do início"),
        (sp("14:10"), sp("15:00"), "blocos de 30"),
        (sp("08:00"), sp("09:00"), "já passou"),
        (sp("14:00", day=17), sp("15:00", day=17), "não atende"),  # terça sem janela
    ],
)
def test_invalid_slots(start, end, message):
    with pytest.raises(ScheduleError, match=message):
        validate_slot(start, end, MON, NOW)


def test_naive_datetime_rejected():
    with pytest.raises(ScheduleError, match="fuso"):
        validate_slot(datetime(2026, 11, 16, 14), datetime(2026, 11, 16, 15), MON, NOW)


def test_cost_rounds_up():
    assert cost(10, sp("14:00"), sp("16:00")) == 20
    assert cost(15, sp("14:00"), sp("14:30")) == 8


def test_free_slots_respect_windows():
    slots = free_slots(date(2026, 11, 16), MON, [], NOW)
    local = [s.start.astimezone(sp("00:00").tzinfo).strftime("%H:%M") for s in slots]
    assert local[0] == "10:00" and "12:00" not in local and "12:30" not in local
    assert local[-1] == "17:30"


def test_window_validation():
    with pytest.raises(ValueError):
        Window(weekday=0, start="10:00", end="09:00")
    with pytest.raises(ValueError):
        Window(weekday=0, start="10:15", end="11:00")
    Window(weekday=6, start="00:00", end="24:00")
