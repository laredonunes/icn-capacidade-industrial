"""Dados que a própria máquina informa (adapter.info()) chegando pela API do conector."""

from conftest import agent, user
from helpers import CONSUMER, PROVIDER, book, buy, pair_connector, publish

START, END = "2026-11-16T14:00:00-03:00", "2026-11-16T16:00:00-03:00"

KLIPPER = {
    "limits": {"kind": "travel", "x_min": 0, "x_max": 235, "y_min": 0, "y_max": 235, "z_min": -2, "z_max": 250,
               "max_velocity_mm_s": 500, "max_accel_mm_s2": 12000},
    "nozzle_mm": 0.6,
    "firmware": "Klipper v0.12.0",
    "source": "moonraker",
}  # fmt: skip
OCTO_DELTA = {
    "model": "Minha Delta",
    "limits": {"kind": "printable", "x_min": -90, "x_max": 90, "y_min": -90, "y_max": 90, "z_max": 300, "round_bed": True},
    "source": "octoprint: perfil Delta",
}


def register(client, key, local_id, machine, model=""):
    body = {"local_id": local_id, "name": local_id, "adapter": "moonraker", "model": model, "machine": machine}
    r = client.put(f"/agent/printers/{local_id}", json=body, headers=agent(key))
    assert r.status_code == 200, r.text
    return r.json()


def test_travel_limits_are_stored_but_not_used_as_volume(client):
    key = pair_connector(client)
    p = register(client, key, "vcore", KLIPPER)
    assert p["machine"]["limits"]["x_max"] == 235 and p["machine"]["firmware"] == "Klipper v0.12.0"
    assert p["build_volume"] is None  # limite de movimento passa da mesa
    assert p["nozzle_mm"] == 0.6


def test_printable_volume_and_model_from_machine(client):
    key = pair_connector(client)
    p = register(client, key, "delta", OCTO_DELTA, model="Minha Delta")
    assert p["build_volume"] == {"x_mm": 180, "y_mm": 180, "z_mm": 300}
    assert p["model"] == "Minha Delta" and p["model_id"] is None


def test_machine_volume_wins_over_catalog_but_owner_wins_over_both(client):
    key = pair_connector(client)
    ender = {"model": "Ender-3 V2", "limits": {"kind": "printable", "x_min": 0, "x_max": 230, "y_min": 0, "y_max": 230, "z_max": 250}}
    p = register(client, key, "e3", ender, model="Ender-3 V2")
    assert p["model_id"] == "creality-ender-3-v2"  # reconhecido no catálogo...
    assert p["build_volume"]["x_mm"] == 230  # ...mas o volume é o que a máquina diz (catálogo: 220)

    r = client.patch(f"/printers/{p['printer_id']}", json={"build_volume": {"x_mm": 225, "y_mm": 225, "z_mm": 240}}, headers=user(PROVIDER))
    assert r.status_code == 200
    again = register(client, key, "e3", {**ender, "nozzle_mm": 0.4}, model="Ender-3 V2")
    assert again["build_volume"]["x_mm"] == 225  # o dono editou: o conector não sobrescreve
    assert again["machine"]["nozzle_mm"] == 0.4  # mas os dados da máquina são atualizados


def submit(client, aws, rid, content: bytes):
    aws.client("s3").put_object(Bucket="t-gcode", Key=f"reservations/{rid}/peca.gcode", Body=content)
    return client.post(f"/reservations/{rid}/submit", headers=user(CONSUMER))


def test_gcode_beyond_travel_rejected_without_volume(client, aws):
    key = pair_connector(client)
    p = register(client, key, "vcore", KLIPPER)
    r = client.patch(
        f"/printers/{p['printer_id']}",
        json={"price_per_hour": 10, "region": {"city": "São Paulo", "state": "SP"},
              "availability": [{"weekday": 0, "start": "08:00", "end": "18:00"}], "published": True},
        headers=user(PROVIDER),
    )  # fmt: skip
    assert r.status_code == 200, r.text
    buy(client, 100)
    rid = book(client, p["printer_id"], START, END).json()["reservation"]["reservation_id"]

    r = submit(client, aws, rid, b";TIME:600\nM83\nG0 X10 Y10\nG1 X250 Y10 E5\n")
    assert r.status_code == 422
    assert "limites de movimento" in r.json()["detail"] and "máquina: 0 a 235" in r.json()["detail"]

    r = submit(client, aws, rid, b";TIME:600\nM83\nG0 X10 Y10\nG1 X200 Y10 Z0.2 E5\n")
    assert r.status_code == 200, r.text
    assert not any("volume" in w for w in r.json()["analysis"]["warnings"])  # os limites bastam


def test_delta_origin_from_machine(client, aws):
    key = pair_connector(client)
    p = register(client, key, "delta", OCTO_DELTA, model="Minha Delta")
    publish(client, p["printer_id"])  # o helper põe volume 220×220×250
    client.patch(f"/printers/{p['printer_id']}", json={"build_volume": {"x_mm": 180, "y_mm": 180, "z_mm": 300}}, headers=user(PROVIDER))
    buy(client, 100)
    rid = book(client, p["printer_id"], START, END).json()["reservation"]["reservation_id"]
    r = submit(client, aws, rid, b";TIME:600\nM83\nG0 X-40 Y-40\nG1 X40 Y40 Z0.2 E5\n")
    assert r.status_code == 200, r.text
    assert not any("fora da área" in w for w in r.json()["analysis"]["warnings"])
