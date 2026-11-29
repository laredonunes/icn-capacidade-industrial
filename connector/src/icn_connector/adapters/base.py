"""Interface que todo adapter de máquina implementa.

Para suportar uma máquina nova (Klipper/Moonraker, Bambu, GRBL...), crie uma
subclasse de MachineAdapter e registre-a em adapters/__init__.py.
"""

from abc import ABC, abstractmethod
from typing import ClassVar

from icn_connector.models import MachineInfo, MachineKind, MachineStatus


class AdapterError(Exception):
    """A máquina recusou o comando ou respondeu algo inesperado."""


class MachineAdapter(ABC):
    name: ClassVar[str]

    def __init__(self, machine_id: str, kind: MachineKind) -> None:
        self.machine_id = machine_id
        self.kind = kind

    async def close(self) -> None:  # noqa: B027 - opcional para subclasses
        """Libera conexões. Opcional."""

    async def info(self) -> MachineInfo | None:
        """Modelo, limites dos eixos, bico e firmware, se a máquina informar.
        Opcional: devolve None quando não sabe ou a máquina está fora do ar."""
        return None

    @abstractmethod
    async def status(self) -> MachineStatus:
        """Estado atual. Não deve lançar exceção se a máquina estiver fora do ar:
        nesse caso devolve state=OFFLINE."""

    @abstractmethod
    async def start_job(self, file_name: str, content: bytes) -> None:
        """Envia o arquivo (G-code) e inicia a execução."""

    @abstractmethod
    async def pause(self) -> None: ...

    @abstractmethod
    async def resume(self) -> None: ...

    @abstractmethod
    async def cancel(self) -> None: ...
