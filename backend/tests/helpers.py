"""Atalhos para montar cenários: pareia conector, publica impressora, compra créditos."""

from icn_connector.proof import Receipt, seal

from conftest import SETTINGS, agent, user

PROVIDER, CONSUMER = "user_fornecedor", "user_consumidor"
GCODE = b"G28\nG1 X10 Y10\nG1 X20 Y20\n"
WEEKDAYS_8_TO_18 = [{"weekday": d, "start": "08:00", "end": "18:00"} for d in range(5)]


def pair_connector(client, owner: str = PROVIDER, name: str = "Lab") -> str:
    start = client.post("/pair/start").json()
    assert client.post("/pair/poll", json={"device_code": start["device_code"]}).status_code == 428
    r = client.post("/pair/confirm", json={"user_code": start["user_code"].lower(), "name": name}, headers=user(owner))
    assert r.status_code == 204, r.text
    result = client.post("/pair/poll", json={"device_code": start["device_code"]})
    assert result.status_code == 200, result.text
    return result.json()["connector_key"]


def add_printer(client, key: str, local_id: str = "k1") -> dict:
    body = {"local_id": local_id, "name": f"Creality {local_id}", "adapter": "moonraker", "model": "K1"}
    r = client.put(f"/agent/printers/{local_id}", json=body, headers=agent(key))
    assert r.status_code == 200, r.text
    return r.json()


def publish(client, printer_id: str, owner: str = PROVIDER, price: int = 10, city: str = "São Paulo") -> dict:
    r = client.patch(
        f"/printers/{printer_id}",
        json={
            "price_per_hour": price,
            "region": {"city": city, "state": "sp"},
            "materials": ["PLA", "PETG"],
            "build_volume": {"x_mm": 220, "y_mm": 220, "z_mm": 250},
            "availability": WEEKDAYS_8_TO_18,
            "published": True,
        },
        headers=user(owner),
    )
    assert r.status_code == 200, r.text
    return r.json()


def provider_with_printer(client) -> tuple[str, dict]:
    key = pair_connector(client)
    printer = add_printer(client, key)
    publish(client, printer["printer_id"])
    return key, printer


def buy(client, credits: int, who: str = CONSUMER) -> None:
    assert client.post("/wallet/purchase", json={"credits": credits}, headers=user(who)).status_code == 200


def book(client, printer_id: str, start: str, end: str, who: str = CONSUMER):
    return client.post(
        "/reservations",
        json={"printer_id": printer_id, "start": start, "end": end, "file_name": "peca.gcode"},
        headers=user(who),
    )


def upload_and_submit(client, aws, reservation_id: str, content: bytes = GCODE) -> dict:
    key = f"reservations/{reservation_id}/peca.gcode"
    aws.client("s3").put_object(Bucket=SETTINGS.gcode_bucket, Key=key, Body=content)
    r = client.post(f"/reservations/{reservation_id}/submit", headers=user(CONSUMER))
    assert r.status_code == 200, r.text
    return r.json()


def receipt_for(
    reservation_id: str, printer_id: str, file_sha256: str, outcome: str = "completed", duration_s: float = 5400
) -> dict:
    receipt = seal(
        Receipt(
            receipt_id=reservation_id,
            machine_id=printer_id,
            machine_kind="printer_3d",
            adapter="moonraker",
            file_name="peca.gcode",
            file_sha256=file_sha256,
            started_at="2026-11-16T17:00:00Z",
            finished_at="2026-11-16T18:30:00Z",
            duration_s=duration_s,
            outcome=outcome,
            final_progress=1.0 if outcome == "completed" else 0.4,
            telemetry_samples=2700,
            telemetry_sha256="ab" * 32,
        ),
        "segredo-local",
    )
    return receipt.model_dump(mode="json")


def wallet(client, who: str) -> dict:
    return client.get("/wallet", headers=user(who)).json()["wallet"]
