"""Adapter EXPERIMENTAL para Creality K1 / K1 Max / K1C com firmware de fábrica.

O firmware de fábrica (Creality OS) não expõe o Moonraker, mas mantém um
WebSocket na porta 9999 que o Creality Print usa na rede local. A impressora
envia mensagens JSON parciais (ex.: {"nozzleTemp": "209.8"}) e este adapter
acumula tudo num cache.

O protocolo não é documentado pela Creality. Os campos e códigos abaixo vêm de
projetos da comunidade e PRECISAM ser confirmados na K1 de teste. Rode
`icn-connector probe <ip>` para ver o que a sua impressora realmente envia.

Limite: o envio de arquivos não é suportado por aqui. Para enviar jobs pela
plataforma, habilite o root na K1 e instale o Moonraker (adapter "moonraker").
"""

import asyncio
import contextlib
import json
import logging
from typing import Any

import websockets

from icn_connector.adapters.base import AdapterError, MachineAdapter
from icn_connector.models import JobProgress, MachineInfo, MachineKind, MachineState, MachineStatus, Temperature

log = logging.getLogger(__name__)

DEFAULT_PORT = 9999
HEARTBEAT_S = 10.0

# Campo "state" (a confirmar na impressora real)
_STATE = {
    0: (MachineState.IDLE, "Pronta"),
    1: (MachineState.WORKING, "Imprimindo"),
    2: (MachineState.IDLE, "Concluída"),
    3: (MachineState.ERROR, "Falha"),
    4: (MachineState.IDLE, "Interrompida"),
    5: (MachineState.PAUSED, "Pausada"),
}


def _num(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_status(data: dict[str, Any]) -> tuple[MachineState, str, dict[str, Temperature], JobProgress | None]:
    """Converte o cache de campos da Creality para o modelo comum."""
    raw_state = data.get("state")
    code = int(raw_state) if _num(raw_state) is not None else None
    state, text = _STATE.get(code, (MachineState.IDLE, f"estado desconhecido: {raw_state!r}"))

    temperatures: dict[str, Temperature] = {}
    for name, actual_key, target_key in (
        ("tool0", "nozzleTemp", "targetNozzleTemp"),
        ("bed", "bedTemp0", "targetBedTemp0"),
        ("chamber", "boxTemp", None),
    ):
        if actual_key in data:
            temperatures[name] = Temperature(
                actual=_num(data.get(actual_key)), target=_num(data.get(target_key)) if target_key else None
            )

    job = None
    file_path = data.get("printFileName")
    if file_path:
        progress = (_num(data.get("printProgress")) or 0.0) / 100.0
        if code == 2:
            progress = 1.0
        job = JobProgress(
            file_name=str(file_path).rsplit("/", 1)[-1],
            progress=min(max(progress, 0.0), 1.0),
            elapsed_s=_num(data.get("printJobTime")),
            remaining_s=_num(data.get("printLeftTime")),
        )
    return state, text, temperatures, job


class CrealityAdapter(MachineAdapter):
    name = "creality"

    def __init__(
        self,
        machine_id: str,
        host: str,
        port: int = DEFAULT_PORT,
        kind: MachineKind = MachineKind.PRINTER_3D,
        *,
        reconnect_s: float = 3.0,
    ) -> None:
        super().__init__(machine_id, kind)
        self.url = f"ws://{host}:{port}"
        self.reconnect_s = reconnect_s
        self.data: dict[str, Any] = {}
        self._ws: Any = None
        self._task: asyncio.Task | None = None
        self._last_error = "conectando..."

    # ---- conexão -----------------------------------------------------------

    def _ensure_listener(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._listen())

    async def _listen(self) -> None:
        while True:
            try:
                async with websockets.connect(self.url, open_timeout=5, ping_interval=None) as ws:
                    self._ws = ws
                    self._last_error = ""
                    heartbeat = asyncio.create_task(self._heartbeat(ws))
                    try:
                        async for message in ws:
                            self._handle(message)
                    finally:
                        heartbeat.cancel()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # rede, recusa, timeout...
                self._last_error = f"sem conexão com {self.url}: {exc}"
            self._ws = None
            await asyncio.sleep(self.reconnect_s)

    async def _heartbeat(self, ws: Any) -> None:
        while True:
            await asyncio.sleep(HEARTBEAT_S)
            await ws.send(json.dumps({"ModeCode": "heart_beat"}))

    def _handle(self, message: str | bytes) -> None:
        try:
            payload = json.loads(message)
        except (json.JSONDecodeError, TypeError):
            return  # ex.: resposta "ok" do heartbeat
        if isinstance(payload, dict):
            self.data.update(payload)

    async def close(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task

    # ---- leitura -----------------------------------------------------------

    async def info(self) -> MachineInfo | None:
        """Só o nome do modelo (campo "model", a confirmar com `probe`). O volume
        vem do catálogo da plataforma, que reconhece "K1", "K1 Max" etc."""
        self._ensure_listener()
        model = str(self.data.get("model") or "").strip()
        if not model:
            return None
        return MachineInfo(model=model, source="creality: websocket")

    async def status(self) -> MachineStatus:
        self._ensure_listener()
        if self._ws is None or not self.data:
            return MachineStatus(
                machine_id=self.machine_id,
                kind=self.kind,
                adapter=self.name,
                state=MachineState.OFFLINE,
                state_text=self._last_error or "aguardando dados da impressora",
            )
        state, text, temperatures, job = parse_status(self.data)
        return MachineStatus(
            machine_id=self.machine_id,
            kind=self.kind,
            adapter=self.name,
            state=state,
            state_text=text,
            temperatures=temperatures,
            job=job,
        )

    # ---- comandos ----------------------------------------------------------

    async def _send(self, params: dict[str, Any]) -> None:
        self._ensure_listener()
        if self._ws is None:
            raise AdapterError("sem conexão com a impressora")
        await self._ws.send(json.dumps({"method": "set", "params": params}))

    async def start_job(self, file_name: str, content: bytes) -> None:
        raise AdapterError(
            "envio de arquivos não suportado no firmware de fábrica da K1. "
            "Habilite o root e use o adapter 'moonraker', ou inicie a impressão pela tela."
        )

    async def pause(self) -> None:
        await self._send({"pause": 1})

    async def resume(self) -> None:
        await self._send({"pause": 0})

    async def cancel(self) -> None:
        await self._send({"stop": 1})


async def probe(host: str, port: int = DEFAULT_PORT, seconds: float = 5.0) -> dict[str, Any]:
    """Conecta, escuta por alguns segundos e devolve todos os campos recebidos."""
    data: dict[str, Any] = {}
    async with websockets.connect(f"ws://{host}:{port}", open_timeout=5, ping_interval=None) as ws:
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(seconds):
                async for message in ws:
                    with contextlib.suppress(json.JSONDecodeError, TypeError):
                        payload = json.loads(message)
                        if isinstance(payload, dict):
                            data.update(payload)
    return data
