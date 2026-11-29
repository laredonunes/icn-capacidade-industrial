"""Envio do arquivo antes de reservar."""

from conftest import SETTINGS, agent, user
from helpers import CONSUMER, buy, provider_with_printer, wallet

START, END = "2026-11-16T14:00:00-03:00", "2026-11-16T16:00:00-03:00"  # 2 h

GOOD = b";TIME:5400\n;Generated with Cura_SteamEngine 5.6.0\nM83\nG0 X10 Y10\nG1 X60 Y40 Z0.2 E5\n"  # 1h30
SLOW = b";TIME:9000\nM83\nG0 X10 Y10\nG1 X60 Y40 Z0.2 E5\n"  # 2h30
HUGE = b";TIME:600\nM83\nG0 X0 Y0\nG1 X300 Y0 E5\n"


def upload(client, aws, content: bytes, who: str = CONSUMER) -> str:
    r = client.post("/uploads", headers=user(who))
    assert r.status_code == 201, r.text
    body = r.json()
    assert "X-Amz-Signature" in body["upload_url"]
    key = f"uploads/{who}/{body['upload_id']}"
    aws.client("s3").put_object(Bucket=SETTINGS.gcode_bucket, Key=key, Body=content)
    return body["upload_id"]


def check(client, upload_id: str, printer_id: str, who: str = CONSUMER):
    return client.post(f"/uploads/{upload_id}/check", json={"printer_id": printer_id}, headers=user(who))


def reserve(client, printer_id: str, upload_id: str, start=START, end=END):
    body = {"printer_id": printer_id, "start": start, "end": end, "file_name": "peca.gcode", "upload_id": upload_id}
    return client.post("/reservations", json=body, headers=user(CONSUMER))


def test_check_before_booking_suggests_slots(client, aws):
    _, printer = provider_with_printer(client)
    uid = upload(client, aws, GOOD)
    r = check(client, uid, printer["printer_id"])
    assert r.status_code == 200, r.text
    c = r.json()
    assert c["problems"] == []
    assert c["needed_s"] == 5400
    assert c["suggested_slots"] == 4  # 1h30 + 10% = 1h39 -> 4 blocos de 30 min
    assert c["analysis"]["slicer"].startswith("Cura") and c["analysis"]["bounds"]["x_max"] == 60
    # sem horário, tempo longo não é problema ainda
    assert check(client, upload(client, aws, SLOW), printer["printer_id"]).json()["problems"] == []


def test_check_reports_piece_that_does_not_fit(client, aws):
    _, printer = provider_with_printer(client)
    c = check(client, upload(client, aws, HUGE), printer["printer_id"]).json()
    assert len(c["problems"]) == 1 and "não cabe na mesa" in c["problems"][0]


def test_booking_with_upload_is_ready_at_once(client, aws, clock):
    key, printer = provider_with_printer(client)
    buy(client, 100)
    uid = upload(client, aws, GOOD)
    r = reserve(client, printer["printer_id"], uid)
    assert r.status_code == 201, r.text
    created = r.json()
    assert created["upload_url"] is None
    res = created["reservation"]
    assert res["state"] == "ready" and res["analysis"]["estimated_s"] == 5400 and res["file_size"] == len(GOOD)
    assert wallet(client, CONSUMER)["held"] == 20
    # o arquivo foi copiado para a reserva e o conector recebe o job normalmente
    clock.advance(hours=3, minutes=59)
    job = client.get("/agent/jobs/next", headers=agent(key)).json()
    assert job["reservation_id"] == res["reservation_id"] and job["file_sha256"] == res["file_sha256"]
    copied = aws.client("s3").get_object(Bucket=SETTINGS.gcode_bucket, Key=f"reservations/{res['reservation_id']}/peca.gcode")
    assert copied["Body"].read() == GOOD


def test_rejected_upload_books_nothing(client, aws):
    _, printer = provider_with_printer(client)
    buy(client, 100)
    r = reserve(client, printer["printer_id"], upload(client, aws, SLOW))
    assert r.status_code == 422
    assert "reserva tem 2h" in r.json()["detail"]
    assert wallet(client, CONSUMER) == {"user_id": CONSUMER, "balance": 100, "held": 0}
    assert client.get("/reservations", headers=user(CONSUMER)).json() == []


def test_upload_is_private_to_its_owner(client, aws):
    _, printer = provider_with_printer(client)
    uid = upload(client, aws, GOOD, who="user_outro")
    assert check(client, uid, printer["printer_id"]).status_code == 404  # outra pessoa não acha
    buy(client, 100)
    assert reserve(client, printer["printer_id"], uid).status_code == 404


def test_missing_or_bad_upload_id(client, aws):
    _, printer = provider_with_printer(client)
    assert check(client, "0" * 32, printer["printer_id"]).status_code == 404  # nada enviado
    assert check(client, "NAO-HEX..x", printer["printer_id"]).status_code == 422  # id fora do padrão
    assert reserve(client, printer["printer_id"], "nao-hex").status_code == 422
