"""Máquina simulada: permite rodar a demo sem hardware.

A duração do job é estimada pelo número de linhas de G-code úteis. O estado é
calculado a partir do relógio, então não precisa de tarefa em segundo plano.
"""

import math
import time
from collections.abc import Callable
from dataclasses import dataclass

from icn_connector import __version__
from icn_connector.adapters.base import AdapterError, MachineAdapter
from icn_connector.models import (
    JobProgress,
    MachineInfo,
    MachineKind,
    MachineLimits,
    MachineState,
    MachineStatus,
    Temperature,
)

AMBIENT_C = 25.0


@dataclass
class _SimJob:
    file_name: str
    duration_s: float
    started: float
    paused_total: float = 0.0
    paused_at: float | None = None
    stopped_at_progress: float | None = None  # preenchido ao cancelar


class SimulatorAdapter(MachineAdapter):
    name = "simulator"

    def __init__(
        self,
        machine_id: str,
        kind: MachineKind = MachineKind.PRINTER_3D,
        *,
        speed: float = 1.0,
        seconds_per_line: float = 0.05,
        fail_at: float | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__(machine_id, kind)
        if speed <= 0:
            raise ValueError("speed deve ser > 0")
        self.speed = speed
        self.seconds_per_line = seconds_per_line
        self.fail_at = fail_at  # ex.: 0.5 simula falha na metade do job
        self._clock = clock
        self._job: _SimJob | None = None

    # ---- cálculo de estado -------------------------------------------------

    def _elapsed(self, job: _SimJob, now: float) -> float:
        paused_now = (now - job.paused_at) if job.paused_at is not None else 0.0
        return max(now - job.started - job.paused_total - paused_now, 0.0)

    def _progress(self, job: _SimJob, now: float) -> float:
        if job.stopped_at_progress is not None:
            return job.stopped_at_progress
        return min(self._elapsed(job, now) / job.duration_s, 1.0)

    def _state(self, now: float) -> MachineState:
        job = self._job
        if job is None or job.stopped_at_progress is not None:
            return MachineState.IDLE
        progress = self._progress(job, now)
        if self.fail_at is not None and progress >= self.fail_at:
            return MachineState.ERROR
        if progress >= 1.0:
            return MachineState.IDLE
        if job.paused_at is not None:
            return MachineState.PAUSED
        return MachineState.WORKING

    async def info(self) -> MachineInfo | None:
        if self.kind is not MachineKind.PRINTER_3D:
            return None
        return MachineInfo(
            model="Simulador",
            limits=MachineLimits(kind="printable", x_min=0, x_max=220, y_min=0, y_max=220, z_max=250),
            nozzle_mm=0.4,
            firmware=f"simulador {__version__}",
            source="simulador",
        )

    async def status(self) -> MachineStatus:
        now = self._clock()
        state = self._state(now)
        job = self._job
        progress_info = None
        temperatures: dict[str, Temperature] = {}
        metrics: dict[str, float] = {}

        if job is not None:
            elapsed = self._elapsed(job, now)
            progress = self._progress(job, now)
            if self.fail_at is not None:
                progress = min(progress, self.fail_at)
            progress_info = JobProgress(
                file_name=job.file_name,
                progress=round(progress, 4),
                elapsed_s=round(min(elapsed, job.duration_s), 1),
                remaining_s=round(max(job.duration_s * (1 - progress), 0.0), 1),
            )
            heating_t = elapsed
        else:
            heating_t = 0.0

        active = state in (MachineState.WORKING, MachineState.PAUSED)
        if self.kind is MachineKind.PRINTER_3D:
            temperatures = {
                "tool0": _temp(210.0 if active else 0.0, heating_t if active else 0.0, tau=15),
                "bed": _temp(60.0 if active else 0.0, heating_t if active else 0.0, tau=40),
            }
        else:
            metrics = {
                "spindle_rpm": 12000.0 if state is MachineState.WORKING else 0.0,
                "feed_mm_min": 800.0 if state is MachineState.WORKING else 0.0,
            }

        return MachineStatus(
            machine_id=self.machine_id,
            kind=self.kind,
            adapter=self.name,
            state=state,
            state_text=_STATE_TEXT[state],
            temperatures=temperatures,
            metrics=metrics,
            job=progress_info,
        )

    # ---- comandos ----------------------------------------------------------

    async def start_job(self, file_name: str, content: bytes) -> None:
        if self._state(self._clock()) in (MachineState.WORKING, MachineState.PAUSED):
            raise AdapterError("máquina ocupada com outro job")
        lines = [
            line
            for line in content.decode(errors="ignore").splitlines()
            if line.strip() and not line.lstrip().startswith(";")
        ]
        if not lines:
            raise AdapterError("arquivo sem comandos G-code")
        duration = max(len(lines) * self.seconds_per_line / self.speed, 1.0)
        self._job = _SimJob(file_name=file_name, duration_s=duration, started=self._clock())

    async def pause(self) -> None:
        job = self._require(MachineState.WORKING)
        job.paused_at = self._clock()

    async def resume(self) -> None:
        job = self._require(MachineState.PAUSED)
        assert job.paused_at is not None
        job.paused_total += self._clock() - job.paused_at
        job.paused_at = None

    async def cancel(self) -> None:
        now = self._clock()
        if self._state(now) not in (MachineState.WORKING, MachineState.PAUSED):
            raise AdapterError("nenhum job em andamento")
        assert self._job is not None
        self._job.stopped_at_progress = self._progress(self._job, now)

    def _require(self, expected: MachineState) -> _SimJob:
        state = self._state(self._clock())
        if state is not expected or self._job is None:
            raise AdapterError(f"comando inválido no estado '{state}'")
        return self._job


def _temp(target: float, t: float, tau: float) -> Temperature:
    if target == 0.0:
        return Temperature(actual=AMBIENT_C, target=0.0)
    actual = AMBIENT_C + (target - AMBIENT_C) * (1 - math.exp(-t / tau))
    return Temperature(actual=round(actual, 1), target=target)


_STATE_TEXT = {
    MachineState.OFFLINE: "Offline",
    MachineState.IDLE: "Pronta",
    MachineState.WORKING: "Trabalhando",
    MachineState.PAUSED: "Pausada",
    MachineState.ERROR: "Falha simulada",
}
