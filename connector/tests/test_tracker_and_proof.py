import asyncio

import pytest

from icn_connector.adapters import AdapterError, SimulatorAdapter
from icn_connector.proof import seal, sha256_hex, verify
from icn_connector.tracker import JobTracker


def make_tracker(tmp_path, clock, secret="", **sim_kwargs) -> tuple[JobTracker, SimulatorAdapter]:
    sim = SimulatorAdapter("sim-1", seconds_per_line=1.0, clock=clock, **sim_kwargs)
    return JobTracker(sim, tmp_path, poll_interval_s=0, secret=secret), sim


def test_completed_job_produces_valid_receipt(tmp_path, clock, gcode):
    tracker, _ = make_tracker(tmp_path, clock, secret="maquina-secreta")

    async def scenario():
        await tracker.submit("cubo.gcode", gcode)
        for _ in range(4):
            _, receipt = await tracker.poll_once()
            assert receipt is None
            clock.advance(5)
        _, receipt = await tracker.poll_once()
        return receipt

    receipt = asyncio.run(scenario())
    assert receipt is not None
    assert receipt.outcome == "completed"
    assert receipt.file_sha256 == sha256_hex(gcode)
    assert receipt.telemetry_samples == 5
    assert verify(receipt, "maquina-secreta")
    assert not verify(receipt, "outro-segredo")
    assert tracker.current is None
    assert tracker.get_receipt(receipt.receipt_id) == receipt
    assert tracker.list_receipts() == [receipt]


def test_tampered_receipt_fails_verification(tmp_path, clock, gcode):
    tracker, _ = make_tracker(tmp_path, clock)

    async def scenario():
        await tracker.submit("cubo.gcode", gcode)
        await tracker.poll_once()
        clock.advance(30)
        return (await tracker.poll_once())[1]

    receipt = asyncio.run(scenario())
    assert verify(receipt)
    forged = receipt.model_copy(update={"duration_s": 9999.0})
    assert not verify(forged)
    assert verify(seal(forged))  # re-selar gera outro hash, o que denuncia a mudança
    assert seal(forged).receipt_sha256 != receipt.receipt_sha256


def test_cancel_produces_cancelled_receipt(tmp_path, clock, gcode):
    tracker, _ = make_tracker(tmp_path, clock)

    async def scenario():
        await tracker.submit("cubo.gcode", gcode)
        clock.advance(5)
        await tracker.poll_once()
        await tracker.cancel()
        return (await tracker.poll_once())[1]

    receipt = asyncio.run(scenario())
    assert receipt.outcome == "cancelled"
    assert receipt.final_progress == pytest.approx(0.25)


def test_failure_produces_failed_receipt(tmp_path, clock, gcode):
    tracker, _ = make_tracker(tmp_path, clock, fail_at=0.5)

    async def scenario():
        await tracker.submit("cubo.gcode", gcode)
        await tracker.poll_once()
        clock.advance(12)
        return (await tracker.poll_once())[1]

    assert asyncio.run(scenario()).outcome == "failed"


def test_rejects_second_job(tmp_path, clock, gcode):
    tracker, _ = make_tracker(tmp_path, clock)

    async def scenario():
        await tracker.submit("a.gcode", gcode)
        with pytest.raises(AdapterError):
            await tracker.submit("b.gcode", gcode)

    asyncio.run(scenario())


def test_get_receipt_rejects_path_traversal(tmp_path, clock):
    tracker, _ = make_tracker(tmp_path, clock)
    assert tracker.get_receipt("../../etc/passwd") is None
