"""Configuração via variáveis de ambiente (veja .env.example)."""

import os
from dataclasses import dataclass
from pathlib import Path

from icn_connector.models import MachineKind


@dataclass(frozen=True)
class Settings:
    machine_id: str = "maquina-01"
    machine_kind: MachineKind = MachineKind.PRINTER_3D
    adapter: str = "simulator"
    octoprint_url: str = "http://localhost:5000"
    octoprint_api_key: str = ""
    sim_speed: float = 1.0
    sim_fail_at: float | None = None
    poll_interval_s: float = 2.0
    receipts_dir: Path = Path("receipts")
    receipt_secret: str = ""
    api_token: str = ""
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
            sim_speed=float(env("ICN_SIM_SPEED", cls.sim_speed)),
            sim_fail_at=float(fail_at) if fail_at else None,
            poll_interval_s=float(env("ICN_POLL_INTERVAL", cls.poll_interval_s)),
            receipts_dir=Path(env("ICN_RECEIPTS_DIR", str(cls.receipts_dir))),
            receipt_secret=env("ICN_RECEIPT_SECRET", ""),
            api_token=env("ICN_API_TOKEN", ""),
            host=env("ICN_HOST", cls.host),
            port=int(env("ICN_PORT", cls.port)),
        )
