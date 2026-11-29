import asyncio

import httpx
import pytest

from icn_connector.adapters import AdapterError, MoonrakerAdapter
from icn_connector.models import MachineState


def objects(print_state="printing", progress=0.5, klippy="ready", filename="cubo.gcode", duration=100.0):
    return {
        "result": {
            "status": {
                "webhooks": {"state": klippy, "state_message": "msg"},
                "print_stats": {"state": print_state, "filename": filename, "print_duration": duration, "message": ""},
                "virtual_sdcard": {"progress": progress},
                "extruder": {"temperature": 219.6, "target": 220.0},
                "heater_bed": {"temperature": 59.8, "target": 60.0},
            }
        }
    }


class FakeMoonraker:
    def __init__(self, body=None, status_code=200):
        self.body = body or objects()
        self.status_code = status_code
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if path == "/printer/objects/query":
            return httpx.Response(self.status_code, json=self.body)
        if path == "/server/files/upload":
            return httpx.Response(201, json={"result": {"item": {"path": "cubo.gcode"}, "print_started": True}})
        if path in ("/printer/print/pause", "/printer/print/resume", "/printer/print/cancel"):
            return httpx.Response(200, json={"result": "ok"})
        return httpx.Response(404)


def make(fake) -> MoonrakerAdapter:
    return MoonrakerAdapter("k1", "http://192.168.0.50:7125", transport=httpx.MockTransport(fake))


def test_printing_status():
    status = asyncio.run(make(FakeMoonraker()).status())
    assert status.state is MachineState.WORKING
    assert status.temperatures["tool0"].actual == 219.6
    assert status.temperatures["bed"].target == 60.0
    assert status.job.progress == 0.5
    assert status.job.remaining_s == pytest.approx(100.0)


@pytest.mark.parametrize(
    ("print_state", "klippy", "expected"),
    [
        ("standby", "ready", MachineState.IDLE),
        ("paused", "ready", MachineState.PAUSED),
        ("error", "ready", MachineState.ERROR),
        ("printing", "shutdown", MachineState.ERROR),
        ("printing", "startup", MachineState.OFFLINE),
    ],
)
def test_state_mapping(print_state, klippy, expected):
    fake = FakeMoonraker(objects(print_state=print_state, klippy=klippy))
    assert asyncio.run(make(fake).status()).state is expected


def test_complete_reports_full_progress():
    fake = FakeMoonraker(objects(print_state="complete", progress=0.0))
    status = asyncio.run(make(fake).status())
    assert status.state is MachineState.IDLE
    assert status.job.progress == 1.0


def test_unreachable_is_offline():
    def boom(_):
        raise httpx.ConnectTimeout("timeout")

    adapter = MoonrakerAdapter("k1", "http://10.0.0.1:7125", transport=httpx.MockTransport(boom))
    assert asyncio.run(adapter.status()).state is MachineState.OFFLINE


def test_upload_and_commands():
    fake = FakeMoonraker()
    adapter = make(fake)

    async def scenario():
        await adapter.start_job("cubo.gcode", b"G28\n")
        await adapter.pause()
        await adapter.resume()
        await adapter.cancel()

    asyncio.run(scenario())
    upload = fake.requests[0]
    assert upload.url.path == "/server/files/upload"
    assert b'name="print"' in upload.content
    assert [r.url.path for r in fake.requests[1:]] == [
        "/printer/print/pause",
        "/printer/print/resume",
        "/printer/print/cancel",
    ]


def test_rejected_command():
    def refuse(request):
        return httpx.Response(400, json={"error": {"message": "Print is not paused"}})

    adapter = MoonrakerAdapter("k1", "http://x:7125", transport=httpx.MockTransport(refuse))
    with pytest.raises(AdapterError, match="not paused"):
        asyncio.run(adapter.resume())


class FakeKlipperInfo(FakeMoonraker):
    def __init__(self, kinematics="corexy", lo=(0.0, 0.0, -2.0, 0.0), hi=(235.0, 235.0, 250.0, 0.0)):
        super().__init__()
        self.info_body = {
            "result": {
                "status": {
                    "toolhead": {"axis_minimum": list(lo), "axis_maximum": list(hi), "max_velocity": 500.0, "max_accel": 12000.0},
                    "configfile": {"settings": {"printer": {"kinematics": kinematics}, "extruder": {"nozzle_diameter": 0.4}}},
                }
            }
        }

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/printer/objects/query" and "toolhead" in str(request.url):
            self.requests.append(request)
            return httpx.Response(200, json=self.info_body)
        if request.url.path == "/printer/info":
            return httpx.Response(200, json={"result": {"software_version": "v0.12.0-123"}})
        return super().__call__(request)


def test_info_reads_axis_limits():
    info = asyncio.run(make(FakeKlipperInfo()).info())
    assert info.limits.kind == "travel"
    assert (info.limits.x_max, info.limits.y_max, info.limits.z_min, info.limits.z_max) == (235, 235, -2, 250)
    assert info.limits.max_velocity_mm_s == 500 and info.limits.max_accel_mm_s2 == 12000
    assert info.limits.round_bed is False
    assert info.nozzle_mm == 0.4 and info.firmware == "Klipper v0.12.0-123"
    assert info.model is None  # o Klipper não sabe o modelo


def test_info_delta_is_round():
    fake = FakeKlipperInfo(kinematics="delta", lo=(-150, -150, 0, 0), hi=(150, 150, 410, 0))
    info = asyncio.run(make(fake).info())
    assert info.limits.round_bed is True and info.limits.x_min == -150


def test_info_offline_returns_none():
    def down(request):
        raise httpx.ConnectError("recusado")

    assert asyncio.run(make(down).info()) is None
