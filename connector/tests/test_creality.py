"""Testa o adapter Creality contra um servidor WebSocket local que imita a K1."""

import asyncio
import json

import pytest
import websockets

from icn_connector.adapters import AdapterError, CrealityAdapter
from icn_connector.adapters.creality import parse_status, probe
from icn_connector.models import MachineState

PRINTING = {
    "state": 1,
    "nozzleTemp": "209.85",
    "targetNozzleTemp": "210.00",
    "bedTemp0": "59.90",
    "targetBedTemp0": "60.00",
    "boxTemp": "31",
    "printProgress": 37,
    "printJobTime": 600,
    "printLeftTime": 1020,
    "printFileName": "/usr/data/printer_data/gcodes/cubo.gcode",
}


def test_parse_printing():
    state, _, temps, job = parse_status(PRINTING)
    assert state is MachineState.WORKING
    assert temps["tool0"].actual == pytest.approx(209.85)
    assert temps["chamber"].actual == 31
    assert job.file_name == "cubo.gcode"
    assert job.progress == pytest.approx(0.37)
    assert job.remaining_s == 1020


@pytest.mark.parametrize(
    ("code", "expected"),
    [(0, MachineState.IDLE), (5, MachineState.PAUSED), (3, MachineState.ERROR), ("1", MachineState.WORKING)],
)
def test_parse_states(code, expected):
    assert parse_status({"state": code})[0] is expected


def test_parse_finished_is_full_progress():
    _, _, _, job = parse_status({**PRINTING, "state": 2, "printProgress": 99})
    assert job.progress == 1.0


def test_unknown_state_is_reported():
    state, text, _, _ = parse_status({"state": 42})
    assert state is MachineState.IDLE
    assert "42" in text


async def _fake_k1(received: list):
    async def handler(ws):
        await ws.send(json.dumps({k: PRINTING[k] for k in ("state", "nozzleTemp", "targetNozzleTemp")}))
        await ws.send(json.dumps({k: v for k, v in PRINTING.items() if k not in ("state",)}))
        await ws.send("ok")  # resposta de heartbeat, não é JSON de estado
        async for message in ws:
            received.append(json.loads(message))

    return await websockets.serve(handler, "127.0.0.1", 0)


def test_adapter_against_fake_k1():
    async def scenario():
        received: list = []
        server = await _fake_k1(received)
        port = server.sockets[0].getsockname()[1]
        adapter = CrealityAdapter("k1", "127.0.0.1", port, reconnect_s=0.1)
        try:
            assert (await adapter.status()).state is MachineState.OFFLINE  # ainda conectando
            for _ in range(50):
                status = await adapter.status()
                if status.job is not None:
                    break
                await asyncio.sleep(0.05)
            assert status.state is MachineState.WORKING
            assert status.job.progress == pytest.approx(0.37)
            await adapter.pause()
            await adapter.cancel()
            with pytest.raises(AdapterError, match="root"):
                await adapter.start_job("x.gcode", b"G28")
            await asyncio.sleep(0.1)
            assert received == [{"method": "set", "params": {"pause": 1}}, {"method": "set", "params": {"stop": 1}}]
            assert (await probe("127.0.0.1", port, seconds=0.3))["printProgress"] == 37
        finally:
            await adapter.close()
            server.close()
            await server.wait_closed()

    asyncio.run(scenario())


def test_unreachable_printer_is_offline():
    async def scenario():
        adapter = CrealityAdapter("k1", "127.0.0.1", 1, reconnect_s=0.05)
        try:
            # no Windows a recusa de conexão leva ~2 s (o SO repete o SYN)
            for _ in range(200):
                status = await adapter.status()
                if "sem conexão" in status.state_text:
                    break
                await asyncio.sleep(0.05)
            assert status.state is MachineState.OFFLINE
            assert "sem conexão" in status.state_text
            with pytest.raises(AdapterError):
                await adapter.pause()
        finally:
            await adapter.close()

    asyncio.run(scenario())
