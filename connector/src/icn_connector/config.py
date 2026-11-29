"""Configuração do conector.

- App gráfico e modo `agent`: arquivo ~/.icn-connector/config.json, com a lista de
  impressoras e o endereço da plataforma. A chave do conector fica separada em
  credentials.json, com permissão só do usuário.
- Linha de comando para uma impressora só: variáveis de ambiente (.env.example).
"""

import dataclasses
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from icn_connector.models import MachineKind

APP_DIR = Path(os.environ.get("ICN_HOME", Path.home() / ".icn-connector"))
CONFIG_PATH = APP_DIR / "config.json"
CREDENTIALS_PATH = APP_DIR / "credentials.json"
# API da plataforma em produção (saída api_url do Terraform). ICN_CLOUD_URL troca, ex.: API local.
DEFAULT_CLOUD_URL = os.environ.get("ICN_CLOUD_URL", "https://f4036ox3o8.execute-api.sa-east-1.amazonaws.com")

# Endereço do site (GitHub Pages), que as pessoas copiam do navegador. Ele só serve páginas e
# responde 405 a POST: o conector troca pelo endereço da API.
SITE_HOST = "laredonunes.github.io"


def cloud_api_url(url: str) -> str:
    """Endereço da API a partir do que a pessoa informou (aceita o endereço do site)."""
    url = (url or "").strip().rstrip("/")
    if not url:
        return DEFAULT_CLOUD_URL
    if "://" not in url:
        url = "https://" + url
    if url.split("://", 1)[1].split("/", 1)[0].lower() == SITE_HOST:
        return DEFAULT_CLOUD_URL
    return url


DEFAULT_PORTS = {"simulator": 0, "moonraker": 7125, "creality": 9999, "octoprint": 80}


@dataclass(frozen=True)
class PrinterConfig:
    """Uma impressora ligada a este conector."""

    local_id: str
    name: str
    adapter: str = "simulator"  # simulator | moonraker | creality | octoprint
    kind: MachineKind = MachineKind.PRINTER_3D
    host: str = ""
    port: int = 0
    api_key: str = ""
    sim_speed: float = 1.0
    sim_fail_at: float | None = None

    @property
    def effective_port(self) -> int:
        return self.port or DEFAULT_PORTS.get(self.adapter, 0)

    @property
    def address(self) -> str:
        if self.adapter == "simulator":
            return "simulador"
        return f"{self.host}:{self.effective_port}"

    def to_dict(self) -> dict:
        data = dataclasses.asdict(self)
        data["kind"] = self.kind.value
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "PrinterConfig":
        known = {f.name for f in dataclasses.fields(cls)}
        values = {k: v for k, v in data.items() if k in known}
        values["kind"] = MachineKind(values.get("kind", MachineKind.PRINTER_3D.value))
        return cls(**values)


def slugify(name: str) -> str:
    """local_id a partir do nome: 'Creality K1 #2' -> 'creality-k1-2'."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug[:48] or "impressora"


@dataclass(frozen=True)
class Settings:
    # modo de uma impressora só (CLI e variáveis de ambiente)
    machine_id: str = "maquina-01"
    machine_kind: MachineKind = MachineKind.PRINTER_3D
    adapter: str = "simulator"
    octoprint_url: str = "http://localhost:5000"
    octoprint_api_key: str = ""
    moonraker_url: str = "http://localhost:7125"
    moonraker_api_key: str = ""
    creality_host: str = ""
    creality_port: int = 9999
    sim_speed: float = 1.0
    sim_fail_at: float | None = None
    # geral
    poll_interval_s: float = 2.0
    receipts_dir: Path = Path("receipts")
    receipt_secret: str = ""
    api_token: str = ""
    serve_api: bool = False
    host: str = "127.0.0.1"
    port: int = 8080
    # várias impressoras + plataforma
    printers: tuple[PrinterConfig, ...] = ()
    cloud_url: str = DEFAULT_CLOUD_URL
    cloud_interval_s: float = 5.0

    def printer_list(self) -> list[PrinterConfig]:
        """Impressoras configuradas; sem lista, deriva uma dos campos avulsos."""
        if self.printers:
            return list(self.printers)
        host, port = "", 0
        if self.adapter in ("moonraker", "octoprint"):
            url = urlparse(self.moonraker_url if self.adapter == "moonraker" else self.octoprint_url)
            host, port = url.hostname or "", url.port or 0
        elif self.adapter == "creality":
            host, port = self.creality_host, self.creality_port
        return [
            PrinterConfig(
                local_id=slugify(self.machine_id),
                name=self.machine_id,
                adapter=self.adapter,
                kind=self.machine_kind,
                host=host,
                port=port,
                api_key=self.moonraker_api_key if self.adapter == "moonraker" else self.octoprint_api_key,
                sim_speed=self.sim_speed,
                sim_fail_at=self.sim_fail_at,
            )
        ]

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
            serve_api=True,
            host=env("ICN_HOST", cls.host),
            port=int(env("ICN_PORT", cls.port)),
            cloud_url=env("ICN_CLOUD_URL", cls.cloud_url),
        )

    # ---- persistência (app gráfico / modo agent) --------------------------

    def to_json(self) -> str:
        data = dataclasses.asdict(self)
        data["machine_kind"] = self.machine_kind.value
        data["receipts_dir"] = str(self.receipts_dir)
        data["printers"] = [p.to_dict() for p in self.printers]
        return json.dumps(data, indent=2, ensure_ascii=False)

    @classmethod
    def from_json(cls, text: str) -> "Settings":
        known = {f.name for f in dataclasses.fields(cls)}
        data = {k: v for k, v in json.loads(text).items() if k in known}
        if "machine_kind" in data:
            data["machine_kind"] = MachineKind(data["machine_kind"])
        if "receipts_dir" in data:
            data["receipts_dir"] = Path(data["receipts_dir"])
        data["printers"] = tuple(PrinterConfig.from_dict(p) for p in data.get("printers", []))
        return cls(**data)

    @classmethod
    def load(cls, path: Path = CONFIG_PATH) -> "Settings":
        if path.exists():
            try:
                loaded = cls.from_json(path.read_text())
            except (ValueError, TypeError, KeyError):
                pass  # arquivo corrompido: volta ao padrão
            else:  # config de versões antigas, sem endereço da plataforma
                # vazio (versões antigas) ou endereço do site: vira o da API
                fixed = cloud_api_url(loaded.cloud_url)
                return loaded if fixed == loaded.cloud_url else dataclasses.replace(loaded, cloud_url=fixed)
        return cls(receipts_dir=path.parent / "receipts")

    def save(self, path: Path = CONFIG_PATH) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.to_json())


# ---- credenciais do conector (resultado do pareamento) ---------------------


@dataclass(frozen=True)
class Credentials:
    connector_id: str
    connector_key: str
    cloud_url: str
    owner_id: str = ""


def load_credentials(path: Path = CREDENTIALS_PATH) -> Credentials | None:
    try:
        return Credentials(**json.loads(path.read_text()))
    except (FileNotFoundError, ValueError, TypeError):
        return None


def save_credentials(creds: Credentials, path: Path = CREDENTIALS_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(dataclasses.asdict(creds), indent=2))
    if sys.platform != "win32":
        tmp.chmod(0o600)
    tmp.replace(path)


def delete_credentials(path: Path = CREDENTIALS_PATH) -> None:
    path.unlink(missing_ok=True)
