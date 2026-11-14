"""Descobre qual interface uma impressora expõe a partir do IP."""

import asyncio
import contextlib
from dataclasses import dataclass

import httpx
import websockets

from icn_connector.adapters import creality, moonraker


@dataclass(frozen=True)
class Detected:
    adapter: str
    port: int
    detail: str


async def _moonraker(host: str, client: httpx.AsyncClient) -> Detected | None:
    with contextlib.suppress(httpx.HTTPError, ValueError):
        r = await client.get(f"http://{host}:{moonraker.DEFAULT_PORT}/server/info")
        if r.status_code == 200 and "klippy_state" in r.json().get("result", {}):
            state = r.json()["result"]["klippy_state"]
            return Detected("moonraker", moonraker.DEFAULT_PORT, f"Klipper/Moonraker (klippy: {state})")
        if r.status_code in (401, 403):
            return Detected("moonraker", moonraker.DEFAULT_PORT, "Moonraker (exige API key)")
    return None


async def _octoprint(host: str, client: httpx.AsyncClient) -> Detected | None:
    with contextlib.suppress(httpx.HTTPError):
        r = await client.get(f"http://{host}/")
        if "octoprint" in r.text.lower()[:5000]:
            return Detected("octoprint", 80, "OctoPrint (exige API key)")
    return None


async def _creality(host: str) -> Detected | None:
    with contextlib.suppress(Exception):
        async with websockets.connect(
            f"ws://{host}:{creality.DEFAULT_PORT}", open_timeout=3, ping_interval=None
        ):
            return Detected("creality", creality.DEFAULT_PORT, "Creality OS de fábrica (WebSocket 9999)")
    return None


async def detect(host: str, timeout: float = 3.0) -> list[Detected]:
    """Testa as interfaces conhecidas em paralelo. Ordem do resultado = preferência."""
    async with httpx.AsyncClient(timeout=timeout) as client:
        results = await asyncio.gather(_moonraker(host, client), _octoprint(host, client), _creality(host))
    return [r for r in results if r is not None]
