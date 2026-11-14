"""Configuração via variáveis de ambiente (veja .env.example) ou arquivo JSON (app gráfico)."""

import dataclasses
import json
import os
from dataclasses import dataclass
from pathlib import Path

from icn_connector.models import MachineKind

APP_DIR = Path.home() / ".icn-connector"


@dataclass(frozen=True)
class Settings:
    machine_id: str = "maquina-01"
    machine_kind: MachineKind = MachineKind.PRINTER_3D
    adapter: str = "simulator"  # simulator | octoprint | moonraker | creality
    octoprint_url: str = "http://localhost:5000"
    octoprint_api_key: str = ""
    moonraker_url: str = "http://localhost:7125"
    moonraker_api_key: str = ""
    creality_host: str = ""
    creality_port: int = 9999
    sim_speed: float = 1.0
    sim_fail_at: float | None = None
    poll_interval_s: float = 2.0
    receipts_dir: Path = Path("receipts")
    receipt_secret: str = ""
    api_token: str = ""
    serve_api: bool = True
    host: str = "127.0.0.1"
    port: int = 8080

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ.get
        fail_at = env("ICN_SIM_FAIL_AT")
        return cls(
            machine_id=env("ICN_MACHINE_ID", cls.machine_id),
            machine_kind=MachineKind(env("ICN_MACHINE_KIND", cls.machine_kind.value)),
            adapter=env("ICN_ADAPTER", cls.adapter),
            octoprint_url=env("OCTOPRINT_URL", cls.octoprint_url),
            octoprint_api_key=env("OCTOPRINT_API_KEY", ""),
            moonraker_url=env("MOONRAKER_URL", cls.moonraker_url),
            moonraker_api_key=env("MOONRAKER_API_KEY", ""),
            creality_host=env("CREALITY_HOST", ""),
            creality_port=int(env("CREALITY_PORT", cls.creality_port)),
            sim_speed=float(env("ICN_SIM_SPEED", cls.sim_speed)),
            sim_fail_at=float(fail_at) if fail_at else None,
            poll_interval_s=float(env("ICN_POLL_INTERVAL", cls.poll_interval_s)),
            receipts_dir=Path(env("ICN_RECEIPTS_DIR", str(cls.receipts_dir))),
            receipt_secret=env("ICN_RECEIPT_SECRET", ""),
            api_token=env("ICN_API_TOKEN", ""),
            host=env("ICN_HOST", cls.host),
            port=int(env("ICN_PORT", cls.port)),
        )

    # ---- persistência para o app gráfico ----------------------------------

    def to_json(self) -> str:
        data = dataclasses.asdict(self)
        data["machine_kind"] = self.machine_kind.value
        data["receipts_dir"] = str(self.receipts_dir)
        return json.dumps(data, indent=2, ensure_ascii=False)

    @classmethod
    def from_json(cls, text: str) -> "Settings":
        known = {f.name for f in dataclasses.fields(cls)}
        data = {k: v for k, v in json.loads(text).items() if k in known}
        if "machine_kind" in data:
            data["machine_kind"] = MachineKind(data["machine_kind"])
        if "receipts_dir" in data:
            data["receipts_dir"] = Path(data["receipts_dir"])
        return cls(**data)

    @classmethod
    def load(cls, path: Path) -> "Settings":
        if path.exists():
            try:
                return cls.from_json(path.read_text())
            except (ValueError, TypeError):
                pass  # arquivo corrompido: volta ao padrão
        return cls(receipts_dir=APP_DIR / "receipts")

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.to_json())
