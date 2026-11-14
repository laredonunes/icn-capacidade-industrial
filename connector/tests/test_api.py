import time

from fastapi.testclient import TestClient

from icn_connector.adapters import SimulatorAdapter
from icn_connector.api import create_app
from icn_connector.config import Settings


def make_client(tmp_path, **overrides) -> TestClient:
    settings = Settings(receipts_dir=tmp_path, poll_interval_s=0.05, **overrides)
    sim = SimulatorAdapter("sim-api", seconds_per_line=0.01)  # 20 linhas -> mínimo de 1 s
    return TestClient(create_app(settings, sim))


def test_job_lifecycle_over_http(tmp_path, gcode):
    with make_client(tmp_path) as client:
        assert client.get("/status").json()["state"] == "idle"

        created = client.post("/jobs", files={"file": ("cubo.gcode", gcode)})
        assert created.status_code == 201, created.text
        job_id = created.json()["job_id"]

        busy = client.post("/jobs", files={"file": ("outro.gcode", gcode)})
        assert busy.status_code == 409

        deadline = time.monotonic() + 5
        while client.get("/job").json() is not None:
            assert time.monotonic() < deadline, "job não terminou"
            time.sleep(0.1)

        receipt = client.get(f"/receipts/{job_id}").json()
        assert receipt["outcome"] == "completed"
        assert client.get(f"/receipts/{job_id}/verify").json()["valid"] is True
        assert len(client.get("/receipts").json()) == 1


def test_commands_without_job_return_409(tmp_path):
    with make_client(tmp_path) as client:
        assert client.post("/job/pause").status_code == 409
        assert client.get("/receipts/naoexiste").status_code == 404


def test_api_token(tmp_path):
    with make_client(tmp_path, api_token="t0ken") as client:
        assert client.get("/health").status_code == 401
        ok = client.get("/health", headers={"Authorization": "Bearer t0ken"})
        assert ok.status_code == 200
