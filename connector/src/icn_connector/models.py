"""Modelos comuns a todas as máquinas, independentes do fabricante."""

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


def utcnow() -> datetime:
    return datetime.now(UTC)


class MachineKind(StrEnum):
    PRINTER_3D = "printer_3d"
    CNC = "cnc"


class MachineState(StrEnum):
    OFFLINE = "offline"  # sem comunicação com a máquina
    IDLE = "idle"  # pronta para receber trabalho
    WORKING = "working"  # imprimindo / usinando
    PAUSED = "paused"
    ERROR = "error"


class Temperature(BaseModel):
    actual: float | None = None
    target: float | None = None


class JobProgress(BaseModel):
    file_name: str | None = None
    progress: float = Field(0.0, ge=0.0, le=1.0, description="0 a 1")
    elapsed_s: float | None = None
    remaining_s: float | None = None


class MachineStatus(BaseModel):
    machine_id: str
    kind: MachineKind
    adapter: str
    state: MachineState
    state_text: str = ""
    temperatures: dict[str, Temperature] = Field(default_factory=dict)
    metrics: dict[str, float] = Field(default_factory=dict, description="ex.: spindle_rpm, feed_mm_min")
    job: JobProgress | None = None
    timestamp: datetime = Field(default_factory=utcnow)
