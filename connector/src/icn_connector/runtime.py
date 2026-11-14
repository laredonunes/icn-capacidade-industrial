"""Executa adapter, tracker e (opcionalmente) a API HTTP num event loop próprio,
em uma thread separada. Usado pelo app gráfico, que roda na thread principal."""

import asyncio
import contextlib
import logging
import threading
from collections.abc import Coroutine
from concurrent.futures import Future
from typing import Any, TypeVar

from icn_connector.adapters import build_adapter
from icn_connector.adapters.detect import Detected, detect
from icn_connector.config import Settings
from icn_connector.tracker import JobTracker

log = logging.getLogger(__name__)
T = TypeVar("T")


class Runtime:
    def __init__(self) -> None:
        self.loop = asyncio.new_event_loop()
        self.tracker: JobTracker | None = None
        self.settings: Settings | None = None
        self.api_url: str | None = None
        self.api_error: str | None = None
        self._tasks: list[asyncio.Task] = []
        self._server: Any = None
        self._thread = threading.Thread(target=self._run_loop, name="icn-runtime", daemon=True)
        self._thread.start()

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def call(self, coro: Coroutine[Any, Any, T]) -> Future[T]:
        """Agenda uma coroutine no loop do runtime (chamável de qualquer thread)."""
        return asyncio.run_coroutine_threadsafe(coro, self.loop)

    # ---- ciclo de vida -----------------------------------------------------

    def start(self, settings: Settings) -> Future[None]:
        return self.call(self._start(settings))

    async def _start(self, settings: Settings) -> None:
        await self._stop()
        adapter = build_adapter(settings)
        tracker = JobTracker(
            adapter, settings.receipts_dir, poll_interval_s=settings.poll_interval_s, secret=settings.receipt_secret
        )
        self.tracker, self.settings = tracker, settings
        self._tasks.append(asyncio.create_task(tracker.run(), name="tracker"))
        if settings.serve_api:
            await self._start_api(settings, tracker)

    async def _start_api(self, settings: Settings, tracker: JobTracker) -> None:
        import uvicorn

        from icn_connector.api import create_app

        config = uvicorn.Config(
            create_app(settings, tracker=tracker), host=settings.host, port=settings.port, log_config=None
        )
        server = uvicorn.Server(config)
        self._server = server

        async def serve() -> None:
            try:
                await server.serve()
            except (SystemExit, OSError) as exc:  # uvicorn chama sys.exit se a porta estiver ocupada
                self.api_error = f"não foi possível abrir a porta {settings.port} ({exc})"

        self._tasks.append(asyncio.create_task(serve(), name="api"))
        for _ in range(50):  # até 5 s para subir
            if server.started or self.api_error:
                break
            await asyncio.sleep(0.1)
        if server.started:
            self.api_url = f"http://{settings.host}:{settings.port}"
        elif not self.api_error:
            self.api_error = "a API não respondeu a tempo"

    async def _stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        for task in self._tasks:
            if task.get_name() != "api":
                task.cancel()
        for task in self._tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await asyncio.wait_for(task, timeout=5)
        if self.tracker is not None:
            with contextlib.suppress(Exception):
                await self.tracker.adapter.close()
        self._tasks.clear()
        self._server = None
        self.tracker = None
        self.api_url = None
        self.api_error = None

    def shutdown(self) -> None:
        with contextlib.suppress(Exception):
            self.call(self._stop()).result(timeout=8)
        self.loop.call_soon_threadsafe(self.loop.stop)
        self._thread.join(timeout=2)

    # ---- utilidades --------------------------------------------------------

    def detect(self, host: str) -> Future[list[Detected]]:
        return self.call(detect(host))
