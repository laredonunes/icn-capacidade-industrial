"""Calibração do tempo estimado com os recibos."""

from datetime import UTC, datetime, timedelta

from icn_connector.proof import Receipt

from icn_backend import timing
from icn_backend.models import GcodeAnalysis, PrintTiming, Reservation, ReservationState, TimingSample

from conftest import agent, user
from helpers import CONSUMER, book, buy, provider_with_printer, receipt_for

NOW = datetime(2026, 11, 16, 18, 0, tzinfo=UTC)


def reservation(estimated_s=3600, source="fatiador") -> Reservation:
    return Reservation(
        reservation_id="r1", printer_id="p1", connector_id="c1", provider_id="a", consumer_id="b",
        start=NOW, end=NOW + timedelta(hours=2), cost=10, state=ReservationState.RUNNING, file_name="x.gcode",
        analysis=GcodeAnalysis(moves=10, estimated_s=estimated_s, estimate_source=source, slicer="Cura_SteamEngine 5"),
        created_at=NOW, updated_at=NOW,
    )  # fmt: skip


def receipt(duration_s=4500, outcome="completed") -> Receipt:
    return Receipt.model_validate(receipt_for("r1", "p1", "ab" * 32, outcome=outcome, duration_s=duration_s))


def sample(ratio: float, source="fatiador", rid="r") -> TimingSample:
    return TimingSample(reservation_id=rid, source=source, estimated_s=1000, actual_s=round(1000 * ratio), at=NOW)


def test_sample_only_from_useful_receipts():
    s = timing.sample_from(reservation(), receipt(4500))
    assert s.ratio == 1.25 and s.source == "fatiador" and s.slicer == "Cura_SteamEngine 5"
    assert timing.sample_from(reservation(), receipt(4500, outcome="cancelled")) is None
    assert timing.sample_from(reservation(estimated_s=60), receipt(80)) is None  # curta demais
    assert timing.sample_from(reservation(), receipt(3600 * 4)) is None  # 4x: pausa longa, não é ritmo
    assert timing.sample_from(reservation(), receipt(1000)) is None  # 0,28x: estranho
    no_analysis = reservation().model_copy(update={"analysis": None})
    assert timing.sample_from(no_analysis, receipt()) is None


def test_factor_is_median_per_source_after_min_samples():
    t = PrintTiming(samples=[sample(1.2, rid="a"), sample(1.3, rid="b")])
    assert t.factor("fatiador") is None  # só 2
    t = timing.add_sample(t, sample(2.0, rid="c"))  # um ponto fora não puxa a mediana
    assert t.factor("fatiador") == 1.3
    assert t.factor("calculado") is None
    t = timing.add_sample(t, sample(1.25, rid="c"))  # mesmo recibo de novo substitui
    assert len(t.samples) == 3 and t.factor("fatiador") == 1.25


def test_keeps_only_recent_samples():
    t = None
    for i in range(30):
        t = timing.add_sample(t, sample(1.0 + i / 100, rid=str(i)))
    assert len(t.samples) == timing.KEEP
    assert t.samples[0].reservation_id == "10"


def test_adjust_fills_corrected_estimate():
    t = PrintTiming(samples=[sample(1.2, rid=str(i)) for i in range(3)])
    a = timing.adjust(GcodeAnalysis(moves=1, estimated_s=6000, estimate_source="fatiador"), t)
    assert (a.adjusted_s, a.adjust_factor, a.adjust_samples) == (7200, 1.2, 3)
    untouched = timing.adjust(GcodeAnalysis(moves=1, estimated_s=6000, estimate_source="calculado"), t)
    assert untouched.adjusted_s is None


# ---- ponta a ponta ------------------------------------------------------------------


def gcode(seconds: int) -> bytes:
    return f";TIME:{seconds}\n;Generated with Cura_SteamEngine 5.6.0\nM83\nG0 X10 Y10\nG1 X60 Y40 Z0.2 E5\n".encode()


def submit(client, aws, rid: str, content: bytes):
    aws.client("s3").put_object(Bucket="t-gcode", Key=f"reservations/{rid}/peca.gcode", Body=content)
    return client.post(f"/reservations/{rid}/submit", headers=user(CONSUMER))


def print_job(client, aws, clock, key, printer_id, day: int, estimated_s: int, actual_s: int) -> None:
    start = f"2026-11-{16 + day}T14:00:00-03:00"
    end = f"2026-11-{16 + day}T16:00:00-03:00"
    rid = book(client, printer_id, start, end).json()["reservation"]["reservation_id"]
    ready = submit(client, aws, rid, gcode(estimated_s)).json()
    clock.now = datetime.fromisoformat(start).astimezone(UTC)
    job = client.get("/agent/jobs/next", headers=agent(key)).json()
    client.post(f"/agent/jobs/{rid}/started", headers=agent(key))
    body = receipt_for(rid, printer_id, ready["file_sha256"], duration_s=actual_s)
    assert client.post(f"/agent/jobs/{rid}/receipt", json=body, headers=agent(key)).json()["valid"]
    assert job["reservation_id"] == rid


def test_receipts_calibrate_next_estimates(client, aws, clock):
    key, printer = provider_with_printer(client)
    pid = printer["printer_id"]
    buy(client, 200)
    # esta máquina leva 25% a mais que o Cura diz
    for day in range(3):
        print_job(client, aws, clock, key, pid, day, estimated_s=3600, actual_s=4500)
    mine = client.get("/printers/mine", headers=user("user_fornecedor")).json()[0]
    assert len(mine["timing"]["samples"]) == 3

    clock.now = datetime(2026, 11, 19, 12, 0, tzinfo=UTC)
    rid = book(client, pid, "2026-11-20T14:00:00-03:00", "2026-11-20T16:00:00-03:00").json()["reservation"]["reservation_id"]
    # Cura diz 1h40 (cabe em 2h), mas com o histórico são 2h05: não cabe
    r = submit(client, aws, rid, gcode(6000))
    assert r.status_code == 422
    assert r.json()["detail"] == (
        "a impressão está estimada em 2h05 pelo histórico desta máquina (Cura: 1h40), "
        "mas a reserva tem 2h: reserve mais tempo"
    )
    r = submit(client, aws, rid, gcode(4800))  # 1h20 -> 1h40 ajustado
    assert r.status_code == 200, r.text
    a = r.json()["analysis"]
    assert (a["estimated_s"], a["adjusted_s"], a["adjust_factor"], a["adjust_samples"]) == (4800, 6000, 1.25, 3)


def test_owner_edit_does_not_erase_timing(client, aws, clock):
    key, printer = provider_with_printer(client)
    buy(client, 100)
    print_job(client, aws, clock, key, printer["printer_id"], 0, estimated_s=3600, actual_s=4000)
    client.patch(f"/printers/{printer['printer_id']}", json={"description": "nova"}, headers=user("user_fornecedor"))
    client.put("/agent/printers/k1", json={"local_id": "k1", "name": "K1", "adapter": "moonraker"}, headers=agent(key))
    mine = client.get("/printers/mine", headers=user("user_fornecedor")).json()[0]
    assert mine["description"] == "nova" and len(mine["timing"]["samples"]) == 1
