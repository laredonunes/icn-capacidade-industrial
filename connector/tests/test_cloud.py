"""CloudSync contra uma plataforma falsa (httpx.MockTransport)."""

import asyncio
import json

import httpx
import pytest

from icn_connector.adapters.simulator import SimulatorAdapter
from icn_connector.cloud import CloudAuthError, CloudClient, CloudPrinter, CloudSync, pair
from icn_connector.config import PrinterConfig
from icn_connector.proof import sha256_hex, verify
from icn_connector.tracker import JobTracker

SECRET = "segredo"
pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


class FakePlatform:
    def __init__(self, gcode: bytes) -> None:
        self.gcode = gcode
        self.printers: dict[str, dict] = {"antiga": {"local_id": "antiga"}}
        self.deleted: list[str] = []
        self.heartbeats: list[dict] = []
        self.jobs: list[dict] = []
        self.started: list[str] = []
        self.receipts: dict[str, dict] = {}
        self.cancel: list[str] = []
        self.receipt_fail = 0
        self.polls = 0

    def job(self, rid: str, local_id: str, sha: str | None = None) -> None:
        self.jobs.append(
            {
                "reservation_id": rid,
                "printer_local_id": local_id,
                "file_name": "peca.gcode",
                "file_sha256": sha or sha256_hex(self.gcode),
                "download_url": f"https://s3.fake/{rid}",
            }
        )

    def handler(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path, request.method
        if path == "/pair/start":
            return httpx.Response(
                200,
                json={
                    "device_code": "dev",
                    "user_code": "ABCD-EFGH",
                    "verification_url": "https://site/conectar?code=ABCD-EFGH",
                    "expires_in": 5,
                    "interval": 0.01,
                },
            )
        if path == "/pair/poll":
            self.polls += 1
            if self.polls < 2:
                return httpx.Response(428, json={"detail": "pendente"})
            return httpx.Response(200, json={"connector_id": "c1", "connector_key": "icn_ck_c1_s", "owner_id": "u1"})
        if request.headers.get("Authorization") != "Bearer icn_ck_c1_s":
            return httpx.Response(401, json={"detail": "chave inválida"})
        if path == "/agent/me":
            return httpx.Response(200, json={"connector_id": "c1", "printers": list(self.printers.values())})
        if path.startswith("/agent/printers/"):
            lid = path.rsplit("/", 1)[1]
            if method == "DELETE":
                self.deleted.append(lid)
                self.printers.pop(lid, None)
                return httpx.Response(204)
            self.printers[lid] = json.loads(request.content)
            return httpx.Response(200, json={"printer_id": f"p-{lid}", "local_id": lid})
        if path == "/agent/heartbeat":
            self.heartbeats.append(json.loads(request.content))
            ids, self.cancel = self.cancel, []
            return httpx.Response(200, json={"cancel_reservation_ids": ids})
        if path == "/agent/jobs/next":
            ready = request.url.params.get_list("ready")
            for job in self.jobs:
                if job["printer_local_id"] in ready:
                    self.jobs.remove(job)
                    return httpx.Response(200, json=job)
            return httpx.Response(204)
        if path.endswith("/started"):
            self.started.append(path.split("/")[3])
            return httpx.Response(200, json={})
        if path.endswith("/receipt"):
            if self.receipt_fail:
                self.receipt_fail -= 1
                return httpx.Response(503, json={"detail": "fora do ar"})
            rid = path.split("/")[3]
            self.receipts[rid] = json.loads(request.content)
            return httpx.Response(200, json={"valid": True})
        return httpx.Response(404)


@pytest.fixture
def platform(gcode):
    return FakePlatform(gcode)


def make_sync(tmp_path, platform, local_ids=("k1",)):
    async def downloader(url: str) -> bytes:
        return platform.gcode

    client = CloudClient(
        "https://api.fake", "icn_ck_c1_s", transport=httpx.MockTransport(platform.handler), downloader=downloader
    )
    printers = {}
    for lid in local_ids:
        adapter = SimulatorAdapter(lid, speed=100)
        tracker = JobTracker(adapter, tmp_path / "receipts", poll_interval_s=0.01, secret=SECRET)
        printers[lid] = CloudPrinter(PrinterConfig(local_id=lid, name=lid.upper()), tracker)
    return CloudSync(client, printers, tmp_path / "outbox.json", interval_s=0.01)


async def run_until_receipt(sync: CloudSync, tracker: JobTracker, platform: FakePlatform, rid: str) -> None:
    for _ in range(500):
        await tracker.poll_once()
        await sync.step()
        if rid in platform.receipts:
            return
        await asyncio.sleep(0.01)
    raise AssertionError("recibo não chegou")


async def test_pair_shows_code_and_returns_credentials(platform):
    shown = []
    creds = await pair("https://api.fake/", shown.append, transport=httpx.MockTransport(platform.handler))
    assert shown[0]["user_code"] == "ABCD-EFGH"
    assert (creds.connector_id, creds.connector_key, creds.owner_id) == ("c1", "icn_ck_c1_s", "u1")


async def test_register_upserts_printers_and_removes_stale(tmp_path, platform):
    sync = make_sync(tmp_path, platform, ("k1", "k2"))
    await sync.register()
    assert set(platform.printers) == {"k1", "k2"}
    assert platform.deleted == ["antiga"]
    assert sync.printers["k1"].tracker.adapter.machine_id == "p-k1"
    # o simulador informa modelo, volume e bico
    assert platform.printers["k1"]["model"] == "Simulador"
    assert platform.printers["k1"]["machine"]["limits"]["x_max"] == 220
    assert platform.printers["k1"]["machine"]["nozzle_mm"] == 0.4


async def test_machine_info_retried_when_printer_was_off(tmp_path, platform, monkeypatch):
    import icn_connector.cloud as cloud

    sync = make_sync(tmp_path, platform)
    adapter = sync.printers["k1"].tracker.adapter
    real_info = adapter.info
    adapter.info = lambda: asyncio.sleep(0, None)  # desligada: não informa nada
    await sync.register()
    assert "machine" not in platform.printers["k1"]

    adapter.info = real_info
    await sync.printers["k1"].tracker.poll_once()
    await sync.refresh_info()
    assert "machine" not in platform.printers["k1"]  # ainda dentro do intervalo de nova tentativa

    monkeypatch.setattr(cloud, "INFO_RETRY_S", 0.0)
    await sync.refresh_info()
    assert platform.printers["k1"]["machine"]["model"] == "Simulador"


async def test_full_job_cycle(tmp_path, platform):
    sync = make_sync(tmp_path, platform)
    tracker = sync.printers["k1"].tracker
    await tracker.poll_once()
    await sync.step()
    assert platform.heartbeats[0]["printers"][0]["local_id"] == "k1"

    platform.job("r1", "k1")
    await sync.step()
    assert platform.started == ["r1"]
    assert tracker.current.job_id == "r1"

    await run_until_receipt(sync, tracker, platform, "r1")
    receipt = platform.receipts["r1"]
    assert receipt["outcome"] == "completed" and receipt["machine_id"] == "p-k1"
    assert not sync.pending and not sync.jobs


async def test_bad_hash_sends_failed_receipt(tmp_path, platform):
    sync = make_sync(tmp_path, platform)
    await sync.printers["k1"].tracker.poll_once()
    platform.job("r2", "k1", sha="0" * 64)
    await sync.step()
    assert platform.started == []
    assert platform.receipts["r2"]["outcome"] == "failed"
    assert sync.printers["k1"].tracker.current is None


async def test_receipt_waits_in_outbox_when_platform_is_down(tmp_path, platform):
    sync = make_sync(tmp_path, platform)
    tracker = sync.printers["k1"].tracker
    await tracker.poll_once()
    platform.job("r3", "k1")
    await sync.step()
    platform.receipt_fail = 3
    while tracker.current is not None:
        await tracker.poll_once()
        await asyncio.sleep(0.01)
    assert "r3" in sync.pending
    await sync.step()  # falha: continua na fila, também no disco
    assert "r3" in json.loads((tmp_path / "outbox.json").read_text())["pending"]

    # conector reinicia: a fila é recarregada do disco
    sync2 = make_sync(tmp_path, platform)
    assert "r3" in sync2.pending
    platform.receipt_fail = 0
    await sync2.step()
    assert "r3" in platform.receipts and not sync2.pending
    from icn_connector.proof import Receipt

    assert verify(Receipt.model_validate(platform.receipts["r3"]), SECRET)


async def test_platform_cancel_stops_job(tmp_path, platform):
    sync = make_sync(tmp_path, platform)
    tracker = sync.printers["k1"].tracker
    tracker.adapter.speed = 0.5  # devagar o bastante para cancelar no meio
    await tracker.poll_once()
    platform.job("r4", "k1")
    await sync.step()
    platform.cancel = ["r4"]
    await run_until_receipt(sync, tracker, platform, "r4")
    assert platform.receipts["r4"]["outcome"] == "cancelled"


async def test_bad_key_marks_auth_failed(tmp_path, platform):
    sync = make_sync(tmp_path, platform)
    sync.client._http.headers["Authorization"] = "Bearer errada"
    with pytest.raises(CloudAuthError):
        await sync.step()
    task = asyncio.create_task(sync.run())
    await asyncio.sleep(0.05)
    task.cancel()
    assert sync.auth_failed and not sync.online
