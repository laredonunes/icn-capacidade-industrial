"""Executa as impressoras (adapter + tracker de cada uma) e a sincronização com a
plataforma num event loop próprio, em outra thread. Usado pelo app gráfico (que
roda na thread principal) e pelo modo `icn-connector agent`."""

import asyncio
import contextlib
import logging
import threading
from collections.abc import Callable, Coroutine
from concurrent.futures import Future
from dataclasses import dataclass
from typing import Any, TypeVar

from icn_connector.adapters import MachineAdapter, build_printer_adapter
from icn_connector.adapters.detect import Detected, detect
from icn_connector.cloud import CloudClient, CloudPrinter, CloudSync, pair
from icn_connector.config import Credentials, PrinterConfig, Settings
from icn_connector.tracker import JobTracker

log = logging.getLogger(__name__)
T = TypeVar("T")


@dataclass
class PrinterRuntime:
    config: PrinterConfig
    adapter: MachineAdapter | None = None
    tracker: JobTracker | None = None
    error: str | None = None  # configuração inválida (ex.: sem IP)


class Runtime:
    def __init__(self) -> None:
        self.loop = asyncio.new_event_loop()
        self.settings: Settings | None = None
        self.credentials: Credentials | None = None
        self.printers: dict[str, PrinterRuntime] = {}
        self.cloud: CloudSync | None = None
        self._client: CloudClient | None = None
        self._tasks: list[asyncio.Task] = []
        self._thread = threading.Thread(target=self._run_loop, name="icn-runtime", daemon=True)
        self._thread.start()

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def call(self, coro: Coroutine[Any, Any, T]) -> Future[T]:
        """Agenda uma coroutine no loop do runtime (chamável de qualquer thread)."""
        return asyncio.run_coroutine_threadsafe(coro, self.loop)

    # ---- ciclo de vida -----------------------------------------------------

    def start(self, settings: Settings, credentials: Credentials | None = None) -> Future[None]:
        return self.call(self._start(settings, credentials))

    async def _start(self, settings: Settings, credentials: Credentials | None) -> None:
        await self._stop()
        self.settings, self.credentials = settings, credentials
        for config in settings.printer_list():
            runtime = PrinterRuntime(config)
            try:
                runtime.adapter = build_printer_adapter(config)
            except ValueError as exc:
                runtime.error = str(exc)
                self.printers[config.local_id] = runtime
                continue
            runtime.tracker = JobTracker(
                runtime.adapter,
                settings.receipts_dir,
                poll_interval_s=settings.poll_interval_s,
                secret=settings.receipt_secret,
            )
            self.printers[config.local_id] = runtime
            self._tasks.append(asyncio.create_task(runtime.tracker.run(), name=f"tracker-{config.local_id}"))

        if credentials and credentials.cloud_url:
            self._client = CloudClient(credentials.cloud_url, credentials.connector_key)
            cloud_printers = {
                lid: CloudPrinter(p.config, p.tracker) for lid, p in self.printers.items() if p.tracker is not None
            }
            self.cloud = CloudSync(
                self._client,
                cloud_printers,
                settings.receipts_dir.parent / "cloud_outbox.json",
                interval_s=settings.cloud_interval_s,
            )
            self._tasks.append(asyncio.create_task(self.cloud.run(), name="cloud"))

    async def _stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await asyncio.wait_for(task, timeout=5)
        for runtime in self.printers.values():
            if runtime.adapter is not None:
                with contextlib.suppress(Exception):
                    await runtime.adapter.close()
        if self._client is not None:
            with contextlib.suppress(Exception):
                await self._client.close()
        self._tasks.clear()
        self.printers = {}
        self.cloud = None
        self._client = None

    def shutdown(self) -> None:
        with contextlib.suppress(Exception):
            self.call(self._stop()).result(timeout=10)
        self.loop.call_soon_threadsafe(self.loop.stop)
        self._thread.join(timeout=2)

    # ---- utilidades --------------------------------------------------------

    def tracker(self, local_id: str) -> JobTracker | None:
        runtime = self.printers.get(local_id)
        return runtime.tracker if runtime else None

    def detect(self, host: str) -> Future[list[Detected]]:
        return self.call(detect(host))

    def pair(
        self, cloud_url: str, on_code: Callable[[dict], None], cancelled: Callable[[], bool] = lambda: False
    ) -> Future[Credentials]:
        return self.call(pair(cloud_url, on_code, cancelled=cancelled))
