from icn_connector.adapters.base import AdapterError, MachineAdapter
from icn_connector.adapters.creality import CrealityAdapter
from icn_connector.adapters.moonraker import MoonrakerAdapter
from icn_connector.adapters.octoprint import OctoPrintAdapter
from icn_connector.adapters.simulator import SimulatorAdapter
from icn_connector.config import PrinterConfig, Settings

ADAPTERS: dict[str, type[MachineAdapter]] = {
    SimulatorAdapter.name: SimulatorAdapter,
    MoonrakerAdapter.name: MoonrakerAdapter,
    CrealityAdapter.name: CrealityAdapter,
    OctoPrintAdapter.name: OctoPrintAdapter,
}


def build_adapter(settings: Settings) -> MachineAdapter:
    match settings.adapter:
        case "simulator":
            return SimulatorAdapter(
                settings.machine_id,
                settings.machine_kind,
                speed=settings.sim_speed,
                fail_at=settings.sim_fail_at,
            )
        case "octoprint":
            return OctoPrintAdapter(
                settings.machine_id,
                settings.octoprint_url,
                settings.octoprint_api_key,
                settings.machine_kind,
            )
        case "moonraker":
            return MoonrakerAdapter(
                settings.machine_id,
                settings.moonraker_url,
                settings.moonraker_api_key,
                settings.machine_kind,
            )
        case "creality":
            if not settings.creality_host:
                raise ValueError("informe o IP da impressora Creality")
            return CrealityAdapter(
                settings.machine_id, settings.creality_host, settings.creality_port, settings.machine_kind
            )
    raise ValueError(f"adapter desconhecido: {settings.adapter!r}. Opções: {', '.join(ADAPTERS)}")


def build_printer_adapter(printer: PrinterConfig, machine_id: str | None = None) -> MachineAdapter:
    """Adapter de uma impressora da lista. `machine_id` vira o id nos recibos
    (o id da impressora na plataforma, depois de registrada)."""
    mid = machine_id or printer.local_id
    port = printer.effective_port
    match printer.adapter:
        case "simulator":
            return SimulatorAdapter(mid, printer.kind, speed=printer.sim_speed, fail_at=printer.sim_fail_at)
        case "moonraker":
            return MoonrakerAdapter(mid, f"http://{printer.host}:{port}", printer.api_key, printer.kind)
        case "octoprint":
            return OctoPrintAdapter(mid, f"http://{printer.host}:{port}", printer.api_key, printer.kind)
        case "creality":
            if not printer.host:
                raise ValueError(f"informe o IP da impressora '{printer.name}'")
            return CrealityAdapter(mid, printer.host, port, printer.kind)
    raise ValueError(f"adapter desconhecido: {printer.adapter!r}. Opções: {', '.join(ADAPTERS)}")


__all__ = [
    "ADAPTERS",
    "AdapterError",
    "CrealityAdapter",
    "MachineAdapter",
    "MoonrakerAdapter",
    "OctoPrintAdapter",
    "SimulatorAdapter",
    "build_adapter",
    "build_printer_adapter",
]
