import socket
import time
from pathlib import Path

import httpx

from icn_connector.config import Settings
from icn_connector.models import MachineKind
from icn_connector.runtime import Runtime


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_settings_json_roundtrip(tmp_path):
    s = Settings(adapter="creality", creality_host="192.168.0.50", machine_kind=MachineKind.CNC, sim_fail_at=0.3)
    path = tmp_path / "config.json"
    s.save(path)
    assert Settings.load(path) == s


def test_settings_load_ignores_unknown_and_corrupt(tmp_path):
    path = tmp_path / "config.json"
    path.write_text('{"adapter": "moonraker", "campo_antigo": 1}')
    assert Settings.load(path).adapter == "moonraker"
    path.write_text("{quebrado")
    assert Settings.load(path).adapter == "simulator"


def test_runtime_runs_job_and_api(tmp_path, gcode):
    port = free_port()
    settings = Settings(receipts_dir=Path(tmp_path), poll_interval_s=0.05, sim_speed=100, port=port)
    runtime = Runtime()
    try:
        runtime.start(settings).result(timeout=10)
        assert runtime.api_url == f"http://127.0.0.1:{port}"
        assert httpx.get(f"{runtime.api_url}/health").json()["ok"] is True

        tracker = runtime.tracker
        runtime.call(tracker.submit("cubo.gcode", gcode)).result(timeout=5)
        deadline = time.monotonic() + 5
        while tracker.current is not None:
            assert time.monotonic() < deadline
            time.sleep(0.05)
        assert httpx.get(f"{runtime.api_url}/receipts").json()[0]["outcome"] == "completed"

        # reconectar com outra configuração derruba a API anterior
        runtime.start(Settings(receipts_dir=Path(tmp_path), serve_api=False)).result(timeout=10)
        assert runtime.api_url is None
    finally:
        runtime.shutdown()


def test_runtime_reports_busy_port(tmp_path):
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        port = busy.getsockname()[1]
        runtime = Runtime()
        try:
            runtime.start(Settings(receipts_dir=Path(tmp_path), port=port)).result(timeout=10)
            assert runtime.api_url is None
            assert str(port) in runtime.api_error
            assert runtime.tracker is not None  # o conector continua funcionando sem a API
        finally:
            runtime.shutdown()
