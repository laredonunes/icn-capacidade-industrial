"""Adapter para impressoras Klipper via Moonraker (API HTTP).

Serve para qualquer impressora Klipper com Moonraker, incluindo a Creality K1
com root habilitado e Moonraker instalado (porta padrão 7125).

Referência: https://moonraker.readthedocs.io/en/latest/web_api/
"""

import contextlib

import httpx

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

DEFAULT_PORT = 7125
QUERY = "/printer/objects/query?webhooks&print_stats&virtual_sdcard&extruder&heater_bed"
INFO_QUERY = "/printer/objects/query?toolhead&configfile=settings"
ROUND_KINEMATICS = {"delta", "rotary_delta", "polar"}


def _float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None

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

    async def info(self) -> MachineInfo | None:
        """Limites dos eixos, velocidade e aceleração (toolhead), cinemática e bico
        (printer.cfg). O Klipper não sabe o nome do modelo."""
        try:
            response = await self._request("GET", INFO_QUERY)
            if response.status_code != 200:
                return None
            status = response.json().get("result", {}).get("status", {})
            version = await self._request("GET", "/printer/info")
        except (AdapterError, ValueError):
            return None
        toolhead = status.get("toolhead", {})
        settings = status.get("configfile", {}).get("settings", {})
        lo, hi = toolhead.get("axis_minimum") or [], toolhead.get("axis_maximum") or []
        limits = None
        if len(lo) >= 3 and len(hi) >= 3:
            limits = MachineLimits(
                kind="travel",
                x_min=lo[0], x_max=hi[0], y_min=lo[1], y_max=hi[1], z_min=lo[2], z_max=hi[2],
                round_bed=settings.get("printer", {}).get("kinematics", "") in ROUND_KINEMATICS,
                max_velocity_mm_s=_float(toolhead.get("max_velocity")),
                max_accel_mm_s2=_float(toolhead.get("max_accel")),
            )  # fmt: skip
        firmware = None
        if version.status_code == 200:
            with contextlib.suppress(ValueError):
                software = version.json().get("result", {}).get("software_version")
                firmware = f"Klipper {software}" if software else None
        return MachineInfo(
            limits=limits,
            nozzle_mm=_float(settings.get("extruder", {}).get("nozzle_diameter")),
            firmware=firmware,
            source="moonraker",
        )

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
