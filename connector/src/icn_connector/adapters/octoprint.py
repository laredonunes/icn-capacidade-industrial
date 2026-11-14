"""Adapter para impressoras controladas pelo OctoPrint (API REST).

Referência: https://docs.octoprint.org/en/master/api/
Precisa de uma API key (OctoPrint > Settings > Application Keys).
"""

import httpx

from icn_connector.adapters.base import AdapterError, MachineAdapter
from icn_connector.models import JobProgress, MachineKind, MachineState, MachineStatus, Temperature


class OctoPrintAdapter(MachineAdapter):
    name = "octoprint"

    def __init__(
        self,
        machine_id: str,
        base_url: str,
        api_key: str,
        kind: MachineKind = MachineKind.PRINTER_3D,
        *,
        timeout: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(machine_id, kind)
        if not api_key:
            raise ValueError("OctoPrint precisa de API key")
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={"X-Api-Key": api_key},
            timeout=timeout,
            transport=transport,
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        try:
            response = await self._client.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise AdapterError(f"OctoPrint inacessível: {exc}") from exc
        if response.status_code in (401, 403):
            raise AdapterError("OctoPrint recusou a API key")
        return response

    # ---- leitura -----------------------------------------------------------

    async def status(self) -> MachineStatus:
        try:
            printer = await self._request("GET", "/api/printer")
        except AdapterError as exc:
            return self._offline(str(exc))

        if printer.status_code == 409:
            # OctoPrint no ar, mas sem conexão serial com a impressora
            return self._offline("OctoPrint sem conexão com a impressora")
        if printer.status_code != 200:
            return self._offline(f"OctoPrint respondeu HTTP {printer.status_code}")

        data = printer.json()
        state_info = data.get("state", {})
        temperatures = {
            name: Temperature(actual=value.get("actual"), target=value.get("target"))
            for name, value in data.get("temperature", {}).items()
            if isinstance(value, dict) and "actual" in value
        }

        return MachineStatus(
            machine_id=self.machine_id,
            kind=self.kind,
            adapter=self.name,
            state=_map_state(state_info.get("flags", {})),
            state_text=state_info.get("text", ""),
            temperatures=temperatures,
            job=await self._job_progress(),
        )

    async def _job_progress(self) -> JobProgress | None:
        try:
            response = await self._request("GET", "/api/job")
        except AdapterError:
            return None
        if response.status_code != 200:
            return None
        data = response.json()
        file_name = (data.get("job") or {}).get("file", {}).get("name")
        if not file_name:
            return None
        progress = data.get("progress") or {}
        completion = progress.get("completion")
        return JobProgress(
            file_name=file_name,
            progress=min(max((completion or 0.0) / 100.0, 0.0), 1.0),
            elapsed_s=progress.get("printTime"),
            remaining_s=progress.get("printTimeLeft"),
        )

    def _offline(self, reason: str) -> MachineStatus:
        return MachineStatus(
            machine_id=self.machine_id,
            kind=self.kind,
            adapter=self.name,
            state=MachineState.OFFLINE,
            state_text=reason,
        )

    # ---- comandos ----------------------------------------------------------

    async def start_job(self, file_name: str, content: bytes) -> None:
        response = await self._request(
            "POST",
            "/api/files/local",
            files={"file": (file_name, content, "application/octet-stream")},
            data={"select": "true", "print": "true"},
        )
        if response.status_code == 409:
            raise AdapterError("impressora ocupada ou não operacional")
        if response.status_code not in (200, 201):
            raise AdapterError(f"falha no upload: HTTP {response.status_code} {response.text[:200]}")

    async def pause(self) -> None:
        await self._job_command({"command": "pause", "action": "pause"})

    async def resume(self) -> None:
        await self._job_command({"command": "pause", "action": "resume"})

    async def cancel(self) -> None:
        await self._job_command({"command": "cancel"})

    async def _job_command(self, payload: dict) -> None:
        response = await self._request("POST", "/api/job", json=payload)
        if response.status_code == 409:
            raise AdapterError(f"comando '{payload['command']}' inválido no estado atual")
        if response.status_code != 204:
            raise AdapterError(f"OctoPrint respondeu HTTP {response.status_code}")


def _map_state(flags: dict) -> MachineState:
    if flags.get("error"):
        return MachineState.ERROR
    if flags.get("paused") or flags.get("pausing"):
        return MachineState.PAUSED
    if flags.get("printing") or flags.get("cancelling"):
        return MachineState.WORKING
    if flags.get("operational"):
        return MachineState.IDLE
    return MachineState.OFFLINE
