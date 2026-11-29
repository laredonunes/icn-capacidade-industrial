"""Ligação do conector com a plataforma ICN.

- `pair()`: login do conector na conta (código mostrado aqui, confirmado no site).
- `CloudSync`: laço que registra as impressoras, envia o status, busca os
  trabalhos reservados e devolve os recibos.

O conector sempre chama a nuvem (funciona atrás de roteador, sem abrir portas).
Recibos ainda não entregues ficam numa fila em disco e são reenviados.
"""

import asyncio
import hashlib
import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from icn_connector import __version__
from icn_connector.adapters.base import AdapterError
from icn_connector.config import Credentials, PrinterConfig, cloud_api_url
from icn_connector.models import MachineInfo, MachineState, MachineStatus, utcnow
from icn_connector.proof import Receipt, seal, sha256_hex
from icn_connector.tracker import JobTracker

log = logging.getLogger(__name__)


class CloudError(Exception):
    pass


class CloudAuthError(CloudError):
    """A plataforma recusou a chave: o conector precisa ser pareado de novo."""


class CloudConflict(CloudError):
    pass


class CloudClient:
    def __init__(
        self,
        base_url: str,
        connector_key: str = "",
        *,
        timeout: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
        downloader: Callable[[str], Any] | None = None,
    ) -> None:
        if not base_url:
            raise CloudError("endereço da plataforma não configurado")
        headers = {"User-Agent": f"icn-connector/{__version__}"}
        if connector_key:
            headers["Authorization"] = f"Bearer {connector_key}"
        self._http = httpx.AsyncClient(
            base_url=cloud_api_url(base_url), headers=headers, timeout=timeout, transport=transport
        )
        self._downloader = downloader

    async def close(self) -> None:
        await self._http.aclose()

    async def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        try:
            response = await self._http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise CloudError(f"plataforma inacessível: {exc}") from exc
        if response.status_code == 401:
            raise CloudAuthError("a plataforma recusou a chave do conector; conecte à conta de novo")
        if response.status_code == 409:
            raise CloudConflict(_detail(response))
        if response.status_code == 405:
            raise CloudError(
                f"o endereço {self._http.base_url} não é a API da plataforma (HTTP 405). "
                "Use o endereço da API, não o do site, ou deixe o campo vazio para usar o padrão."
            )
        if response.status_code >= 400 and response.status_code != 428:
            raise CloudError(f"HTTP {response.status_code}: {_detail(response)}")
        return response

    # ---- pareamento --------------------------------------------------------

    async def pair_start(self) -> dict:
        return (await self._request("POST", "/pair/start")).json()

    async def pair_poll(self, device_code: str) -> dict | None:
        response = await self._request("POST", "/pair/poll", json={"device_code": device_code})
        return None if response.status_code == 428 else response.json()

    # ---- API do conector ---------------------------------------------------

    async def me(self) -> dict:
        return (await self._request("GET", "/agent/me")).json()

    async def upsert_printer(self, printer: PrinterConfig, info: MachineInfo | None = None) -> dict:
        body: dict[str, Any] = {
            "local_id": printer.local_id,
            "name": printer.name,
            "kind": printer.kind.value,
            "adapter": printer.adapter,
        }
        if info is not None:
            body["machine"] = info.model_dump(mode="json")
            if info.model:
                body["model"] = info.model
        return (await self._request("PUT", f"/agent/printers/{printer.local_id}", json=body)).json()

    async def delete_printer(self, local_id: str) -> None:
        await self._request("DELETE", f"/agent/printers/{local_id}")

    async def heartbeat(self, statuses: list[tuple[str, MachineStatus]]) -> list[str]:
        body = {
            "version": __version__,
            "printers": [{"local_id": lid, "status": s.model_dump(mode="json")} for lid, s in statuses],
        }
        return (await self._request("POST", "/agent/heartbeat", json=body)).json()["cancel_reservation_ids"]

    async def next_job(self, ready: list[str]) -> dict | None:
        response = await self._request("GET", "/agent/jobs/next", params={"ready": ready})
        return None if response.status_code == 204 else response.json()

    async def started(self, reservation_id: str) -> None:
        await self._request("POST", f"/agent/jobs/{reservation_id}/started")

    async def send_receipt(self, reservation_id: str, receipt: dict) -> dict:
        return (await self._request("POST", f"/agent/jobs/{reservation_id}/receipt", json=receipt)).json()

    async def download(self, url: str) -> bytes:
        """Baixa o G-code da URL pré-assinada (S3), sem a chave do conector."""
        if self._downloader is not None:
            return await self._downloader(url)
        try:
            async with httpx.AsyncClient(timeout=120) as s3:
                response = await s3.get(url)
                response.raise_for_status()
                return response.content
        except httpx.HTTPError as exc:
            raise CloudError(f"falha ao baixar o arquivo: {exc}") from exc


def _detail(response: httpx.Response) -> str:
    try:
        return str(response.json().get("detail", response.text))
    except ValueError:
        return response.text[:200]


# ---- pareamento ---------------------------------------------------------------


async def pair(
    cloud_url: str,
    on_code: Callable[[dict], None],
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    cancelled: Callable[[], bool] = lambda: False,
) -> Credentials:
    """Mostra o código (via `on_code`) e espera a confirmação no site."""
    client = CloudClient(cloud_url, transport=transport)
    try:
        start = await client.pair_start()
        on_code(start)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + start["expires_in"]
        while loop.time() < deadline:
            if cancelled():
                raise CloudError("pareamento cancelado")
            await asyncio.sleep(start["interval"])
            result = await client.pair_poll(start["device_code"])
            if result is not None:
                return Credentials(
                    connector_id=result["connector_id"],
                    connector_key=result["connector_key"],
                    cloud_url=cloud_url,
                    owner_id=result.get("owner_id", ""),
                )
        raise CloudError("o código expirou; tente de novo")
    finally:
        await client.close()


# ---- sincronização ------------------------------------------------------------


@dataclass
class CloudPrinter:
    config: PrinterConfig
    tracker: JobTracker
    printer_id: str | None = None  # id na plataforma, depois do registro
    info: MachineInfo | None = None  # o que a máquina informou (limites, bico...)
    info_tried_at: float | None = None  # time.monotonic() da última tentativa


INFO_TIMEOUT_S = 5.0
INFO_RETRY_S = 300.0  # máquina desligada no registro: tenta ler de novo a cada 5 min


class CloudSync:
    def __init__(
        self,
        client: CloudClient,
        printers: dict[str, CloudPrinter],
        outbox_path: Path,
        *,
        interval_s: float = 5.0,
    ) -> None:
        self.client = client
        self.printers = printers
        self.outbox_path = outbox_path
        self.interval_s = interval_s
        self.registered = False
        self.online = False
        self.last_error: str | None = None
        self.last_ok = None
        self.auth_failed = False
        self.jobs: dict[str, str] = {}  # reservation_id -> local_id
        self.pending: dict[str, dict] = {}  # reservation_id -> recibo a enviar
        self._load_outbox()
        for printer in printers.values():
            printer.tracker.on_receipt = self.on_receipt

    # ---- fila em disco -----------------------------------------------------

    def _load_outbox(self) -> None:
        try:
            data = json.loads(self.outbox_path.read_text())
            self.jobs, self.pending = data.get("jobs", {}), data.get("pending", {})
        except (FileNotFoundError, ValueError):
            pass

    def _save_outbox(self) -> None:
        self.outbox_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.outbox_path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"jobs": self.jobs, "pending": self.pending}, indent=2))
        tmp.replace(self.outbox_path)

    def on_receipt(self, receipt: Receipt) -> None:
        """Chamado pelo tracker ao fim de cada job; só os da nuvem vão para a fila."""
        if receipt.receipt_id in self.jobs:
            self.pending[receipt.receipt_id] = receipt.model_dump(mode="json")
            self._save_outbox()

    # ---- etapas ------------------------------------------------------------

    async def register(self) -> None:
        me = await self.client.me()
        for printer in self.printers.values():
            await self._read_info(printer)
            info = await self.client.upsert_printer(printer.config, printer.info)
            printer.printer_id = info["printer_id"]
            printer.tracker.adapter.machine_id = info["printer_id"]  # recibos usam o id da plataforma
        for remote in me.get("printers", []):
            if remote["local_id"] not in self.printers:
                try:
                    await self.client.delete_printer(remote["local_id"])
                    log.info("impressora '%s' removida da plataforma", remote["local_id"])
                except CloudError as exc:
                    log.warning("não removi '%s' da plataforma: %s", remote["local_id"], exc)
        self.registered = True

    async def _read_info(self, printer: CloudPrinter) -> None:
        printer.info_tried_at = time.monotonic()
        try:
            async with asyncio.timeout(INFO_TIMEOUT_S):
                printer.info = await printer.tracker.adapter.info()
        except Exception as exc:  # o adapter não deveria lançar, mas não pode travar o registro
            log.warning("não li os dados da máquina '%s': %s", printer.config.local_id, exc)

    async def refresh_info(self) -> None:
        """Quem não informou os dados no registro (estava desligada) tenta de novo."""
        now = time.monotonic()
        for printer in self.printers.values():
            status = printer.tracker.last_status
            due = printer.info_tried_at is None or now - printer.info_tried_at >= INFO_RETRY_S
            if printer.info is not None or not due or status is None or status.state is MachineState.OFFLINE:
                continue
            await self._read_info(printer)
            if printer.info is not None:
                await self.client.upsert_printer(printer.config, printer.info)
                log.info("dados da máquina '%s' enviados à plataforma", printer.config.local_id)

    async def step(self) -> None:
        if not self.registered:
            await self.register()
        await self.refresh_info()
        statuses = [(lid, p.tracker.last_status) for lid, p in self.printers.items() if p.tracker.last_status]
        for reservation_id in await self.client.heartbeat(statuses):
            await self._cancel(reservation_id)
        await self.flush()
        ready = [
            lid
            for lid, p in self.printers.items()
            if p.tracker.current is None and p.tracker.last_status and p.tracker.last_status.state is MachineState.IDLE
        ]
        if ready and (job := await self.client.next_job(ready)):
            await self.run_job(job)

    async def _cancel(self, reservation_id: str) -> None:
        local_id = self.jobs.get(reservation_id)
        printer = self.printers.get(local_id or "")
        current = printer.tracker.current if printer else None
        if printer and current and current.job_id == reservation_id and not current.cancel_requested:
            log.info("plataforma pediu cancelamento da reserva %s", reservation_id)
            try:
                await printer.tracker.cancel()
            except AdapterError as exc:
                log.warning("não consegui cancelar %s: %s", reservation_id, exc)

    async def run_job(self, job: dict) -> None:
        rid, local_id = job["reservation_id"], job["printer_local_id"]
        printer = self.printers.get(local_id)
        self.jobs[rid] = local_id
        self._save_outbox()
        if printer is None:
            log.error("plataforma mandou job para impressora desconhecida '%s'", local_id)
            return
        log.info("reserva %s: baixando %s para '%s'", rid, job["file_name"], local_id)
        try:
            content = await self.client.download(job["download_url"])
            if sha256_hex(content) != job["file_sha256"]:
                raise AdapterError("o arquivo baixado não confere com o SHA-256 da reserva")
            await printer.tracker.submit(job["file_name"], content, job_id=rid)
        except (AdapterError, CloudError) as exc:
            log.error("reserva %s não começou: %s", rid, exc)
            self.pending[rid] = _failed_receipt(printer, job, str(exc)).model_dump(mode="json")
            self._save_outbox()
            await self.flush()
            return
        await self.client.started(rid)

    async def flush(self) -> None:
        for rid, receipt in list(self.pending.items()):
            try:
                result = await self.client.send_receipt(rid, receipt)
                log.info("recibo da reserva %s entregue (válido: %s)", rid, result.get("valid"))
            except CloudConflict as exc:
                log.warning("recibo da reserva %s descartado pela plataforma: %s", rid, exc)
            except CloudAuthError:
                raise
            except CloudError as exc:
                log.warning("recibo da reserva %s fica na fila: %s", rid, exc)
                return
            self.pending.pop(rid, None)
            self.jobs.pop(rid, None)
            self._save_outbox()

    async def run(self) -> None:
        while True:
            try:
                await self.step()
                self.online, self.last_error, self.last_ok, self.auth_failed = True, None, utcnow(), False
            except CloudAuthError as exc:
                self.online, self.last_error, self.auth_failed = False, str(exc), True
            except Exception as exc:  # rede, plataforma fora do ar...
                self.online, self.last_error = False, str(exc)
                log.warning("sincronização com a plataforma falhou: %s", exc)
            await asyncio.sleep(self.interval_s * (6 if self.auth_failed else 1))


def _failed_receipt(printer: CloudPrinter, job: dict, reason: str) -> Receipt:
    """Recibo de falha quando o job nem começou (devolve os créditos ao consumidor)."""
    now = utcnow()
    log.info("gerando recibo de falha: %s", reason)
    return seal(
        Receipt(
            receipt_id=job["reservation_id"],
            machine_id=printer.printer_id or printer.config.local_id,
            machine_kind=printer.config.kind.value,
            adapter=printer.config.adapter,
            file_name=job["file_name"],
            file_sha256=job["file_sha256"],
            started_at=now,
            finished_at=now,
            duration_s=0.0,
            outcome="failed",
            final_progress=0.0,
            telemetry_samples=0,
            telemetry_sha256=hashlib.sha256(b"").hexdigest(),
        ),
        printer.tracker.secret,
    )
