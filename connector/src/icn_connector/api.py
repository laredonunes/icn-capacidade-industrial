"""API HTTP local do conector, consumida pelo backend da plataforma."""

import asyncio
import contextlib
import hmac
from collections.abc import AsyncIterator

from fastapi import Depends, FastAPI, Header, HTTPException, UploadFile
from pydantic import BaseModel

from icn_connector import __version__
from icn_connector.adapters import AdapterError, MachineAdapter, build_adapter
from icn_connector.config import Settings
from icn_connector.models import MachineStatus
from icn_connector.proof import Receipt, verify
from icn_connector.tracker import JobTracker

MAX_UPLOAD_BYTES = 50 * 1024 * 1024


class JobView(BaseModel):
    job_id: str
    file_name: str
    file_sha256: str
    progress: float


class VerifyResult(BaseModel):
    receipt_id: str
    valid: bool


def create_app(
    settings: Settings, adapter: MachineAdapter | None = None, tracker: JobTracker | None = None
) -> FastAPI:
    """Cria a API. Se `tracker` for passado (app gráfico), quem chamou cuida do
    loop de monitoramento e do ciclo de vida do adapter."""
    owns_tracker = tracker is None
    if tracker is None:
        tracker = JobTracker(
            adapter or build_adapter(settings),
            settings.receipts_dir,
            poll_interval_s=settings.poll_interval_s,
            secret=settings.receipt_secret,
        )
    adapter = tracker.adapter

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if not owns_tracker:
            yield
            return
        task = asyncio.create_task(tracker.run())
        try:
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
            await adapter.close()

    async def auth(authorization: str = Header(default="")) -> None:
        if not settings.api_token:
            return
        expected = f"Bearer {settings.api_token}"
        if not hmac.compare_digest(authorization.encode(), expected.encode()):
            raise HTTPException(401, "token inválido")

    app = FastAPI(
        title="ICN Conector",
        version=__version__,
        lifespan=lifespan,
        dependencies=[Depends(auth)],
    )
    app.state.tracker = tracker

    def job_view() -> JobView | None:
        job = tracker.current
        if job is None:
            return None
        return JobView(
            job_id=job.job_id, file_name=job.file_name, file_sha256=job.file_sha256, progress=job.last_progress
        )

    @app.get("/health")
    async def health() -> dict:
        return {"ok": True, "machine_id": adapter.machine_id, "adapter": adapter.name}

    @app.get("/status")
    async def status() -> MachineStatus:
        if tracker.last_status is None:
            status, _ = await tracker.poll_once()
            return status
        return tracker.last_status

    @app.get("/job")
    async def current_job() -> JobView | None:
        return job_view()

    @app.post("/jobs", status_code=201)
    async def submit(file: UploadFile) -> JobView:
        content = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(content) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "arquivo maior que 50 MB")
        try:
            await tracker.submit(file.filename or "job.gcode", content)
        except AdapterError as exc:
            raise HTTPException(409, str(exc)) from exc
        view = job_view()
        assert view is not None
        return view

    async def command(action: str) -> dict:
        try:
            await getattr(tracker, action)()
        except AdapterError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"ok": True}

    @app.post("/job/pause")
    async def pause() -> dict:
        return await command("pause")

    @app.post("/job/resume")
    async def resume() -> dict:
        return await command("resume")

    @app.post("/job/cancel")
    async def cancel() -> dict:
        return await command("cancel")

    @app.get("/receipts")
    async def receipts() -> list[Receipt]:
        return tracker.list_receipts()

    @app.get("/receipts/{receipt_id}")
    async def receipt(receipt_id: str) -> Receipt:
        found = tracker.get_receipt(receipt_id)
        if found is None:
            raise HTTPException(404, "recibo não encontrado")
        return found

    @app.get("/receipts/{receipt_id}/verify")
    async def verify_receipt(receipt_id: str) -> VerifyResult:
        found = await receipt(receipt_id)
        return VerifyResult(receipt_id=receipt_id, valid=verify(found, settings.receipt_secret))

    return app
