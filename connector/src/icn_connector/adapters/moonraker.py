"""Adapter para impressoras Klipper via Moonraker (API HTTP).

Serve para qualquer impressora Klipper com Moonraker, incluindo a Creality K1
com root habilitado e Moonraker instalado (porta padrão 7125).

Referência: https://moonraker.readthedocs.io/en/latest/web_api/
"""

import httpx

from icn_connector.adapters.base import AdapterError, MachineAdapter
from icn_connector.models import JobProgress, MachineKind, MachineState, MachineStatus, Temperature

DEFAULT_PORT = 7125
QUERY = "/printer/objects/query?webhooks&print_stats&virtual_sdcard&extruder&heater_bed"

_PRINT_STATE = {
    "printing": MachineState.WORKING,
    "paused": MachineState.PAUSED,
    "error": MachineState.ERROR,
    "standby": MachineState.IDLE,
    "complete": MachineState.IDLE,
    "cancelled": MachineState.IDLE,
}


class MoonrakerAdapter(MachineAdapter):
    name = "moonraker"

    def __init__(
        self,
        machine_id: str,
        base_url: str,
        api_key: str = "",
        kind: MachineKind = MachineKind.PRINTER_3D,
        *,
        timeout: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(machine_id, kind)
        headers = {"X-Api-Key": api_key} if api_key else {}
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), headers=headers, timeout=timeout, transport=transport
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        try:
            response = await self._client.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise AdapterError(f"Moonraker inacessível: {exc}") from exc
        if response.status_code in (401, 403):
            raise AdapterError("Moonraker recusou o acesso (API key?)")
        return response

    async def status(self) -> MachineStatus:
        try:
            response = await self._request("GET", QUERY)
        except AdapterError as exc:
            return self._status(MachineState.OFFLINE, str(exc))
        if response.status_code != 200:
            return self._status(MachineState.OFFLINE, f"Moonraker respondeu HTTP {response.status_code}")

        objects = response.json().get("result", {}).get("status", {})
        webhooks = objects.get("webhooks", {})
        klippy = webhooks.get("state", "ready")
        if klippy in ("shutdown", "error"):
            return self._status(MachineState.ERROR, webhooks.get("state_message", f"Klipper: {klippy}"))
        if klippy != "ready":
            return self._status(MachineState.OFFLINE, f"Klipper: {klippy}")

        stats = objects.get("print_stats", {})
        print_state = stats.get("state", "standby")
        state = _PRINT_STATE.get(print_state, MachineState.IDLE)

        temperatures = {}
        for key, name in (("extruder", "tool0"), ("heater_bed", "bed")):
            heater = objects.get(key)
            if heater:
                temperatures[name] = Temperature(actual=heater.get("temperature"), target=heater.get("target"))

        job = None
        file_name = stats.get("filename")
        if file_name:
            progress = float(objects.get("virtual_sdcard", {}).get("progress") or 0.0)
            if print_state == "complete":
                progress = 1.0
            elapsed = stats.get("print_duration")
            remaining = None
            if elapsed and 0 < progress < 1:
                remaining = round(elapsed / progress - elapsed, 1)
            job = JobProgress(
                file_name=file_name, progress=min(max(progress, 0.0), 1.0), elapsed_s=elapsed, remaining_s=remaining
            )

        return self._status(state, stats.get("message") or print_state, temperatures, job)

    def _status(self, state, text, temperatures=None, job=None) -> MachineStatus:
        return MachineStatus(
            machine_id=self.machine_id,
            kind=self.kind,
            adapter=self.name,
            state=state,
            state_text=text,
            temperatures=temperatures or {},
            job=job,
        )

    async def start_job(self, file_name: str, content: bytes) -> None:
        response = await self._request(
            "POST",
            "/server/files/upload",
            files={"file": (file_name, content, "application/octet-stream")},
            data={"root": "gcodes", "print": "true"},
        )
        if response.status_code not in (200, 201):
            raise AdapterError(f"falha no upload: HTTP {response.status_code} {response.text[:200]}")

    async def pause(self) -> None:
        await self._command("/printer/print/pause")

    async def resume(self) -> None:
        await self._command("/printer/print/resume")

    async def cancel(self) -> None:
        await self._command("/printer/print/cancel")

    async def _command(self, path: str) -> None:
        response = await self._request("POST", path)
        if response.status_code != 200:
            detail = response.json().get("error", {}).get("message", "") if response.content else ""
            raise AdapterError(f"comando recusado: HTTP {response.status_code} {detail}".strip())
