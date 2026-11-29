"""Modelos comuns a todas as máquinas, independentes do fabricante."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal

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


class MachineLimits(BaseModel):
    """Área que a máquina diz ter, nas coordenadas dela (delta: origem no centro).

    `kind` diz o que os números significam:
    - "travel": até onde os eixos andam (Klipper). Costuma passar um pouco da
      mesa; serve como limite que nenhum G-code pode ultrapassar.
    - "printable": volume de impressão configurado (perfil do OctoPrint).
    """

    kind: Literal["travel", "printable"]
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    z_min: float = 0.0
    z_max: float
    round_bed: bool = False
    max_velocity_mm_s: float | None = None
    max_accel_mm_s2: float | None = None


class MachineInfo(BaseModel):
    """O que a máquina informa sobre si mesma (lido pelo adapter, quando dá)."""

    model: str | None = Field(None, description="nome do modelo, se a máquina souber")
    limits: MachineLimits | None = None
    nozzle_mm: float | None = None
    firmware: str | None = None
    source: str = Field("", description="de onde veio, ex.: 'moonraker', 'octoprint: perfil Default'")
    read_at: datetime = Field(default_factory=utcnow)
