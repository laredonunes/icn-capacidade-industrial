import asyncio

import pytest

from icn_connector.adapters import AdapterError, SimulatorAdapter
from icn_connector.models import MachineKind, MachineState


def make(clock, **kwargs) -> SimulatorAdapter:
    return SimulatorAdapter("sim-1", seconds_per_line=1.0, clock=clock, **kwargs)  # 20 linhas = 20 s


def test_full_job_cycle(clock, gcode):
    sim = make(clock)

    async def scenario():
        assert (await sim.status()).state is MachineState.IDLE
        await sim.start_job("cubo.gcode", gcode)
        clock.advance(10)
        mid = await sim.status()
        assert mid.state is MachineState.WORKING
        assert mid.job.progress == pytest.approx(0.5)
        assert mid.temperatures["tool0"].actual > 25
        clock.advance(10)
        done = await sim.status()
        assert done.state is MachineState.IDLE
        assert done.job.progress == 1.0

    asyncio.run(scenario())


def test_pause_freezes_progress(clock, gcode):
    sim = make(clock)

    async def scenario():
        await sim.start_job("cubo.gcode", gcode)
        clock.advance(5)
        await sim.pause()
        clock.advance(100)
        paused = await sim.status()
        assert paused.state is MachineState.PAUSED
        assert paused.job.progress == pytest.approx(0.25)
        await sim.resume()
        clock.advance(5)
        assert (await sim.status()).job.progress == pytest.approx(0.5)

    asyncio.run(scenario())


def test_cancel_and_busy(clock, gcode):
    sim = make(clock)

    async def scenario():
        await sim.start_job("a.gcode", gcode)
        with pytest.raises(AdapterError):
            await sim.start_job("b.gcode", gcode)
        clock.advance(4)
        await sim.cancel()
        status = await sim.status()
        assert status.state is MachineState.IDLE
        assert status.job.progress == pytest.approx(0.2)
        with pytest.raises(AdapterError):
            await sim.cancel()

    asyncio.run(scenario())


def test_simulated_failure(clock, gcode):
    sim = make(clock, fail_at=0.5)

    async def scenario():
        await sim.start_job("a.gcode", gcode)
        clock.advance(15)
        assert (await sim.status()).state is MachineState.ERROR

    asyncio.run(scenario())


def test_cnc_reports_spindle(clock, gcode):
    sim = SimulatorAdapter("cnc-1", MachineKind.CNC, clock=clock)

    async def scenario():
        await sim.start_job("peca.nc", gcode)
        status = await sim.status()
        assert status.metrics["spindle_rpm"] > 0
        assert status.temperatures == {}

    asyncio.run(scenario())


def test_rejects_empty_file(clock):
    sim = make(clock)
    with pytest.raises(AdapterError):
        asyncio.run(sim.start_job("vazio.gcode", b"; so comentario\n\n"))
