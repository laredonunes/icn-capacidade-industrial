import pytest


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


GCODE = b"; cubo de teste\nG28\nG1 X10 Y10\nG1 X20 Y10\nG1 X20 Y20\nG1 X10 Y20\nM104 S0\n" + b"G1 X1\n" * 14
# 20 linhas úteis -> 1 s com seconds_per_line=0.05


@pytest.fixture
def gcode() -> bytes:
    return GCODE
