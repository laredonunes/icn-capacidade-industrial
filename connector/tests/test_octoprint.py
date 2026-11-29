"""Testa o adapter OctoPrint contra uma API falsa (httpx.MockTransport)."""

import asyncio
import json

import httpx
import pytest

from icn_connector.adapters import AdapterError, OctoPrintAdapter
from icn_connector.models import MachineState

PRINTER_PRINTING = {
    "state": {"text": "Printing", "flags": {"operational": True, "printing": True, "paused": False, "error": False}},
    "temperature": {"tool0": {"actual": 209.8, "target": 210.0}, "bed": {"actual": 59.9, "target": 60.0}},
}
JOB = {
    "job": {"file": {"name": "cubo.gcode"}},
    "progress": {"completion": 42.0, "printTime": 120, "printTimeLeft": 166},
    "state": "Printing",
}


class FakeOctoPrint:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.printer_response = httpx.Response(200, json=PRINTER_PRINTING)
        self.job_command_status = 204

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.headers.get("X-Api-Key") != "segredo":
            return httpx.Response(403)
        match request.method, request.url.path:
            case "GET", "/api/printer":
                return self.printer_response
            case "GET", "/api/job":
                return httpx.Response(200, json=JOB)
            case "POST", "/api/files/local":
                return httpx.Response(201, json={"done": True})
            case "POST", "/api/job":
                return httpx.Response(self.job_command_status)
        return httpx.Response(404)


def make(fake: FakeOctoPrint, api_key: str = "segredo") -> OctoPrintAdapter:
    return OctoPrintAdapter("op-1", "http://octopi.local/", api_key, transport=httpx.MockTransport(fake))


def test_status_maps_printing():
    status = asyncio.run(make(FakeOctoPrint()).status())
    assert status.state is MachineState.WORKING
    assert status.temperatures["tool0"].actual == 209.8
    assert status.job.file_name == "cubo.gcode"
    assert status.job.progress == pytest.approx(0.42)
    assert status.job.remaining_s == 166


@pytest.mark.parametrize(
    ("flags", "expected"),
    [
        ({"operational": True}, MachineState.IDLE),
        ({"operational": True, "paused": True}, MachineState.PAUSED),
        ({"error": True}, MachineState.ERROR),
        ({}, MachineState.OFFLINE),
    ],
)
def test_state_mapping(flags, expected):
    fake = FakeOctoPrint()
    fake.printer_response = httpx.Response(200, json={"state": {"text": "x", "flags": flags}})
    assert asyncio.run(make(fake).status()).state is expected


def test_printer_disconnected_is_offline():
    fake = FakeOctoPrint()
    fake.printer_response = httpx.Response(409, text="Printer is not operational")
    assert asyncio.run(make(fake).status()).state is MachineState.OFFLINE


def test_unreachable_is_offline():
    def boom(request):
        raise httpx.ConnectError("sem rota")

    adapter = OctoPrintAdapter("op-1", "http://octopi.local", "k", transport=httpx.MockTransport(boom))
    status = asyncio.run(adapter.status())
    assert status.state is MachineState.OFFLINE
    assert "inacessível" in status.state_text


def test_bad_api_key_raises_on_command():
    with pytest.raises(AdapterError, match="API key"):
        asyncio.run(make(FakeOctoPrint(), api_key="errada").pause())


def test_start_job_uploads_and_prints():
    fake = FakeOctoPrint()
    asyncio.run(make(fake).start_job("cubo.gcode", b"G28\n"))
    upload = fake.requests[-1]
    assert upload.url.path == "/api/files/local"
    body = upload.content
    assert b'filename="cubo.gcode"' in body
    assert b'name="print"' in body and b"true" in body


@pytest.mark.parametrize(
    ("method", "payload"),
    [
        ("pause", {"command": "pause", "action": "pause"}),
        ("resume", {"command": "pause", "action": "resume"}),
        ("cancel", {"command": "cancel"}),
    ],
)
def test_job_commands(method, payload):
    fake = FakeOctoPrint()
    asyncio.run(getattr(make(fake), method)())
    assert json.loads(fake.requests[-1].content) == payload


def test_job_command_conflict():
    fake = FakeOctoPrint()
    fake.job_command_status = 409
    with pytest.raises(AdapterError, match="inválido"):
        asyncio.run(make(fake).cancel())


def profiles(**volume):
    base = {"width": 220, "depth": 220, "height": 250, "formFactor": "rectangular", "origin": "lowerleft"}
    return {
        "profiles": {
            "outro": {"id": "outro", "current": False, "model": "Outro", "volume": base},
            "_default": {
                "id": "_default", "name": "Ender", "current": True, "model": "Creality Ender-3 V2",
                "volume": {**base, **volume}, "extruder": {"nozzleDiameter": 0.4},
            },
        }
    }  # fmt: skip


class FakeOctoProfiles(FakeOctoPrint):
    def __init__(self, body) -> None:
        super().__init__()
        self.body = body

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/printerprofiles":
            return httpx.Response(200, json=self.body)
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"server": "1.10.2", "text": "OctoPrint 1.10.2"})
        return super().__call__(request)


def test_info_reads_current_profile():
    info = asyncio.run(make(FakeOctoProfiles(profiles())).info())
    assert info.model == "Creality Ender-3 V2"
    assert info.limits.kind == "printable"
    assert (info.limits.x_min, info.limits.x_max, info.limits.z_max) == (0, 220, 250)
    assert info.nozzle_mm == 0.4 and info.firmware == "OctoPrint 1.10.2"
    assert info.source == "octoprint: perfil Ender"


def test_info_centered_circular_bed_and_generic_model():
    body = profiles(width=180, depth=180, formFactor="circular", origin="center")
    body["profiles"]["_default"]["model"] = "Generic RepRap Printer"
    info = asyncio.run(make(FakeOctoProfiles(body)).info())
    assert info.model is None
    assert (info.limits.x_min, info.limits.x_max) == (-90, 90) and info.limits.round_bed is True
