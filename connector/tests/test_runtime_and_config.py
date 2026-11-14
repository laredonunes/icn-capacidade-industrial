import time
from pathlib import Path

from icn_connector.config import (
    Credentials,
    PrinterConfig,
    Settings,
    delete_credentials,
    load_credentials,
    save_credentials,
    slugify,
)
from icn_connector.models import MachineKind
from icn_connector.runtime import Runtime


def test_settings_json_roundtrip_with_printers(tmp_path):
    printers = (
        PrinterConfig(local_id="k1", name="K1", adapter="creality", host="192.168.0.50", kind=MachineKind.PRINTER_3D),
        PrinterConfig(local_id="cnc", name="CNC", adapter="simulator", kind=MachineKind.CNC, sim_fail_at=0.3),
    )
    s = Settings(printers=printers, cloud_url="https://api.exemplo", receipt_secret="x")
    path = tmp_path / "config.json"
    s.save(path)
    assert Settings.load(path) == s


def test_settings_load_ignores_unknown_and_corrupt(tmp_path):
    path = tmp_path / "config.json"
    path.write_text('{"adapter": "moonraker", "campo_antigo": 1}')
    assert Settings.load(path).adapter == "moonraker"
    path.write_text("{quebrado")
    loaded = Settings.load(path)
    assert loaded.adapter == "simulator"
    assert loaded.receipts_dir == tmp_path / "receipts"


def test_printer_list_derives_single_printer_from_env_fields():
    s = Settings(machine_id="Minha K1", adapter="moonraker", moonraker_url="http://10.0.0.5:7125")
    [p] = s.printer_list()
    assert (p.local_id, p.host, p.port, p.adapter) == ("minha-k1", "10.0.0.5", 7125, "moonraker")


def test_printer_config_defaults():
    p = PrinterConfig(local_id="k1", name="K1", adapter="creality", host="1.2.3.4")
    assert p.effective_port == 9999 and p.address == "1.2.3.4:9999"
    assert PrinterConfig(local_id="s", name="S").address == "simulador"
    assert slugify("Creality K1 #2") == "creality-k1-2"
    assert slugify("###") == "impressora"


def test_credentials_roundtrip(tmp_path):
    path = tmp_path / "credentials.json"
    assert load_credentials(path) is None
    creds = Credentials(connector_id="c1", connector_key="icn_ck_c1_x", cloud_url="https://api", owner_id="u1")
    save_credentials(creds, path)
    assert load_credentials(path) == creds
    delete_credentials(path)
    assert load_credentials(path) is None


def test_runtime_runs_several_printers(tmp_path, gcode):
    printers = (
        PrinterConfig(local_id="a", name="A", sim_speed=100),
        PrinterConfig(local_id="b", name="B", sim_speed=100),
        PrinterConfig(local_id="sem-ip", name="Sem IP", adapter="creality"),
    )
    settings = Settings(printers=printers, receipts_dir=Path(tmp_path), poll_interval_s=0.05)
    runtime = Runtime()
    try:
        runtime.start(settings).result(timeout=10)
        assert set(runtime.printers) == {"a", "b", "sem-ip"}
        assert runtime.printers["sem-ip"].error and runtime.tracker("sem-ip") is None
        assert runtime.cloud is None  # sem credenciais, só local

        for lid in ("a", "b"):
            runtime.call(runtime.tracker(lid).submit(f"{lid}.gcode", gcode)).result(timeout=5)
        deadline = time.monotonic() + 5
        while any(runtime.tracker(lid).current for lid in ("a", "b")):
            assert time.monotonic() < deadline
            time.sleep(0.05)
        receipts = sorted(p.name for p in Path(tmp_path).glob("*.json"))
        assert len(receipts) == 2

        # reiniciar com outra lista troca as impressoras
        runtime.start(Settings(printers=printers[:1], receipts_dir=Path(tmp_path))).result(timeout=10)
        assert set(runtime.printers) == {"a"}
    finally:
        runtime.shutdown()


def test_old_config_without_cloud_url_gets_default(tmp_path):
    from icn_connector.config import DEFAULT_CLOUD_URL

    path = tmp_path / "config.json"
    path.write_text('{"cloud_url": "", "printers": []}')
    assert Settings.load(path).cloud_url == DEFAULT_CLOUD_URL
    path.write_text('{"cloud_url": "http://127.0.0.1:8000"}')
    assert Settings.load(path).cloud_url == "http://127.0.0.1:8000"
