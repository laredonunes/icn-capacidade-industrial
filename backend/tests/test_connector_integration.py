"""O conector de verdade (pair + CloudSync + simulador) contra o backend de verdade
(FastAPI em ASGI, DynamoDB/S3 no moto). Cobre o ciclo inteiro: parear, registrar,
publicar, reservar, executar, recibo, pagamento."""

import asyncio
from urllib.parse import unquote, urlparse

import httpx

from icn_connector.adapters.simulator import SimulatorAdapter
from icn_connector.cloud import CloudClient, CloudPrinter, CloudSync, pair
from icn_connector.config import PrinterConfig
from icn_connector.tracker import JobTracker

from conftest import user
from helpers import CONSUMER, GCODE, PROVIDER, book, buy, publish, upload_and_submit, wallet

START, END = "2026-11-16T14:00:00-03:00", "2026-11-16T16:00:00-03:00"


def test_connector_end_to_end(client, aws, clock, tmp_path, monkeypatch):
    from icn_backend.routes import pairing

    monkeypatch.setattr(pairing, "POLL_INTERVAL_S", 0)
    transport = httpx.ASGITransport(app=client.app)
    base = "http://backend"

    async def downloader(url: str) -> bytes:  # a URL pré-assinada aponta para o S3 do moto
        bucket = client.app.state.settings.gcode_bucket
        parsed = urlparse(url)
        key = unquote(parsed.path.lstrip("/"))
        if not parsed.hostname.startswith(f"{bucket}."):  # path-style: /bucket/key
            key = key.split("/", 1)[1]
        return aws.client("s3").get_object(Bucket=bucket, Key=key)["Body"].read()

    async def scenario():
        # 1. parear: o conector mostra o código e a pessoa confirma no site
        def confirm(start: dict) -> None:
            r = client.post("/pair/confirm", json={"user_code": start["user_code"], "name": "Oficina"}, headers=user(PROVIDER))
            assert r.status_code == 204, r.text

        creds = await pair(base, confirm, transport=transport)
        assert creds.owner_id == PROVIDER

        # 2. conector registra a impressora
        adapter = SimulatorAdapter("k1", speed=1000)
        tracker = JobTracker(adapter, tmp_path / "receipts", poll_interval_s=0.01, secret="local")
        api = CloudClient(base, creds.connector_key, transport=transport, downloader=downloader)
        sync = CloudSync(api, {"k1": CloudPrinter(PrinterConfig(local_id="k1", name="K1"), tracker)}, tmp_path / "outbox.json")
        await tracker.poll_once()
        await sync.step()
        printer_id = sync.printers["k1"].printer_id
        assert adapter.machine_id == printer_id

        # 3. fornecedor publica; consumidor compra e reserva
        publish(client, printer_id)
        buy(client, 100)
        r = book(client, printer_id, START, END)
        assert r.status_code == 201, r.text
        rid = r.json()["reservation"]["reservation_id"]
        upload_and_submit(client, aws, rid, GCODE)
        assert client.get("/marketplace/printers", headers=user(CONSUMER)).json()[0]["online"] is True

        # 4. no horário, o conector pega o job, imprime e devolve o recibo
        clock.advance(hours=4)
        await sync.step()
        assert tracker.current is not None and tracker.current.job_id == rid
        for _ in range(500):
            await tracker.poll_once()
            await sync.step()
            if not sync.pending and not sync.jobs:
                break
            await asyncio.sleep(0.01)
        await api.close()
        return rid

    rid = asyncio.run(scenario())
    reservation = client.get(f"/reservations/{rid}", headers=user(CONSUMER)).json()
    assert reservation["state"] == "completed"
    assert wallet(client, CONSUMER) == {"user_id": CONSUMER, "balance": 80, "held": 0}
    assert wallet(client, PROVIDER)["balance"] == 20
    assert client.get(f"/public/receipts/{rid}").json()["valid"] is True
