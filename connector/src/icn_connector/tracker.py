"""Acompanha o job em execução, coleta telemetria e emite o recibo ao final."""

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from icn_connector.adapters.base import AdapterError, MachineAdapter
from icn_connector.models import MachineState, MachineStatus, utcnow
from icn_connector.proof import Outcome, Receipt, TelemetryLog, seal, sha256_hex

log = logging.getLogger(__name__)

DONE_THRESHOLD = 0.999


@dataclass
class ActiveJob:
    job_id: str
    file_name: str
    file_sha256: str
    started_at: datetime
    started_mono: float
    telemetry: TelemetryLog = field(default_factory=TelemetryLog)
    seen_running: bool = False
    cancel_requested: bool = False
    last_progress: float = 0.0


class JobTracker:
    def __init__(
        self,
        adapter: MachineAdapter,
        receipts_dir: Path,
        *,
        poll_interval_s: float = 2.0,
        secret: str = "",
        on_receipt: Callable[[Receipt], None] | None = None,
    ) -> None:
        self.adapter = adapter
        self.receipts_dir = receipts_dir
        self.poll_interval_s = poll_interval_s
        self.secret = secret
        self.on_receipt = on_receipt  # ex.: envio do recibo para a plataforma
        self.current: ActiveJob | None = None
        self.last_status: MachineStatus | None = None
        self._lock = asyncio.Lock()
        receipts_dir.mkdir(parents=True, exist_ok=True)

    # ---- comandos ----------------------------------------------------------

    async def submit(self, file_name: str, content: bytes, job_id: str | None = None) -> ActiveJob:
        """Inicia um job. `job_id` vem do backend quando o pedido chega pela nuvem;
        ele vira o receipt_id, ligando o recibo ao pedido."""
        async with self._lock:
            if self.current is not None:
                raise AdapterError(f"já existe um job em andamento ({self.current.job_id})")
            status = await self.adapter.status()
            if status.state is not MachineState.IDLE:
                raise AdapterError(f"máquina não está pronta (estado: {status.state})")
            await self.adapter.start_job(file_name, content)
            self.current = ActiveJob(
                job_id=job_id or uuid4().hex,
                file_name=file_name,
                file_sha256=sha256_hex(content),
                started_at=utcnow(),
                started_mono=time.monotonic(),
            )
            log.info("job %s iniciado: %s", self.current.job_id, file_name)
            return self.current

    async def pause(self) -> None:
        self._require_job()
        await self.adapter.pause()

    async def resume(self) -> None:
        self._require_job()
        await self.adapter.resume()

    async def cancel(self) -> None:
        job = self._require_job()
        job.cancel_requested = True
        await self.adapter.cancel()

    def _require_job(self) -> ActiveJob:
        if self.current is None:
            raise AdapterError("nenhum job em andamento")
        return self.current

    # ---- monitoramento -----------------------------------------------------

    async def poll_once(self) -> tuple[MachineStatus, Receipt | None]:
        async with self._lock:
            status = await self.adapter.status()
            self.last_status = status
            job = self.current
            if job is None:
                return status, None

            job.telemetry.append(status)
            if status.state in (MachineState.WORKING, MachineState.PAUSED):
                job.seen_running = True
            if job.seen_running and status.job is not None and status.job.file_name == job.file_name:
                job.last_progress = status.job.progress

            outcome = self._outcome(job, status)
            if outcome is None:
                return status, None
            return status, self._finish(job, outcome)

    def _outcome(self, job: ActiveJob, status: MachineStatus) -> Outcome | None:
        if status.state is MachineState.ERROR:
            return "failed"
        if status.state is not MachineState.IDLE:
            return None  # trabalhando, pausada ou offline: continua esperando
        if not job.seen_running:
            # A máquina ainda não começou (ou o IDLE é resto do job anterior).
            return "cancelled" if job.cancel_requested else None
        same_file = status.job is not None and status.job.file_name == job.file_name
        if same_file and job.last_progress >= DONE_THRESHOLD:
            return "completed"
        return "cancelled"  # parou antes do fim (por nós ou direto no painel da máquina)

    def _finish(self, job: ActiveJob, outcome: Outcome) -> Receipt:
        receipt = seal(
            Receipt(
                receipt_id=job.job_id,
                machine_id=self.adapter.machine_id,
                machine_kind=self.adapter.kind.value,
                adapter=self.adapter.name,
                file_name=job.file_name,
                file_sha256=job.file_sha256,
                started_at=job.started_at,
                finished_at=utcnow(),
                duration_s=round(time.monotonic() - job.started_mono, 2),
                outcome=outcome,
                final_progress=job.last_progress,
                telemetry_samples=job.telemetry.samples,
                telemetry_sha256=job.telemetry.digest(),
            ),
            self.secret,
        )
        path = self.receipts_dir / f"{receipt.receipt_id}.json"
        path.write_text(receipt.model_dump_json(indent=2))
        log.info("job %s terminou (%s). recibo %s", job.job_id, outcome, receipt.receipt_sha256)
        self.current = None
        if self.on_receipt is not None:
            try:
                self.on_receipt(receipt)
            except Exception:  # o recibo já está salvo em disco; não derruba o tracker
                log.exception("falha no callback do recibo %s", receipt.receipt_id)
        return receipt

    async def run(self) -> None:
        """Loop de monitoramento; rode como tarefa em segundo plano."""
        while True:
            try:
                await self.poll_once()
            except Exception:  # não derruba o loop por falha pontual
                log.exception("falha ao consultar a máquina")
            await asyncio.sleep(self.poll_interval_s)

    async def wait_for_receipt(self) -> Receipt:
        while True:
            _, receipt = await self.poll_once()
            if receipt is not None:
                return receipt
            await asyncio.sleep(self.poll_interval_s)

    # ---- recibos -----------------------------------------------------------

    def list_receipts(self) -> list[Receipt]:
        receipts = [Receipt.model_validate_json(p.read_text()) for p in self.receipts_dir.glob("*.json")]
        return sorted(receipts, key=lambda r: r.finished_at, reverse=True)

    def get_receipt(self, receipt_id: str) -> Receipt | None:
        if not receipt_id.isalnum():
            return None
        path = self.receipts_dir / f"{receipt_id}.json"
        return Receipt.model_validate_json(path.read_text()) if path.exists() else None
