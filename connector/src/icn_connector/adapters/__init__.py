from icn_connector.adapters.base import AdapterError, MachineAdapter
from icn_connector.adapters.octoprint import OctoPrintAdapter
from icn_connector.adapters.simulator import SimulatorAdapter
from icn_connector.config import Settings

ADAPTERS: dict[str, type[MachineAdapter]] = {
    SimulatorAdapter.name: SimulatorAdapter,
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
    raise ValueError(f"adapter desconhecido: {settings.adapter!r}. Opções: {', '.join(ADAPTERS)}")


__all__ = ["ADAPTERS", "AdapterError", "MachineAdapter", "OctoPrintAdapter", "SimulatorAdapter", "build_adapter"]
