"""Copiloto: entender o pedido (regras ou modelo) e buscar só máquinas reais."""

import json
from datetime import date

import httpx
import pytest
from conftest import ISSUER, PRIVATE_KEY, SETTINGS, user
from fastapi.testclient import TestClient
from helpers import CONSUMER, add_printer, pair_connector, publish

from icn_backend import copilot
from icn_backend.auth import ClerkVerifier
from icn_backend.main import create_app
from icn_backend.settings import Settings

MONDAY = date(2026, 11, 16)


def test_rules_read_sizes_material_place_and_deadline():
    need = copilot.parse_rules("Preciso de 3 peças de 15 x 8 x 4 cm em PETG em Campinas, SP, até sexta", ["Campinas", "São Paulo"], MONDAY)
    assert need.dims == (150, 80, 40)
    assert (need.material, need.city, need.state, need.quantity) == ("PETG", "Campinas", "SP", 3)
    assert need.deadline == date(2026, 11, 20)

    need = copilot.parse_rules("suporte 120x40,5x30 mm abs para amanhã", [], MONDAY)
    assert need.dims == (120, 40.5, 30) and need.material == "ABS" and need.deadline == date(2026, 11, 17)
    assert copilot.parse_rules("peça 10 x 10 x 1 m", [], MONDAY).dims == (10_000, 10_000, 1000)
    assert copilot.parse_rules("entregar 05/01", [], MONDAY).deadline == date(2027, 1, 5)
    empty = copilot.parse_rules("oi", [], MONDAY)
    assert empty.dims is None and empty.material is None and empty.deadline is None


def fake_groq(content: str, status: int = 200) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer chave-teste"
        return httpx.Response(status, json={"choices": [{"message": {"content": content}}]})

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_llm_result_is_validated_and_falls_back():
    settings = Settings(groq_api_key="chave-teste")
    good = json.dumps({"x_mm": 150, "y_mm": 80, "z_mm": 40, "material": "pa", "city": "Campinas", "state": "sp", "deadline": "2026-11-20"})
    need = copilot.parse_llm("texto", settings, MONDAY, fake_groq(good))
    assert need is not None and need.material == "Nylon" and need.state == "SP" and need.dims == (150, 80, 40)
    assert copilot.parse_llm("texto", settings, MONDAY, fake_groq("não é json")) is None
    assert copilot.parse_llm("texto", settings, MONDAY, fake_groq(good, status=500)) is None
    assert copilot.parse_llm("texto", Settings(), MONDAY) is None  # sem chave, nem tenta
    assert copilot.parse_llm("texto", settings, MONDAY, fake_groq('{"x_mm": -5}')) is None


def setup_market(client) -> dict[str, str]:
    key = pair_connector(client)
    ids = {}
    for local_id, volume, materials, city in (
        ("grande", (300, 300, 300), ["PLA", "PETG"], "São Paulo"),
        ("pequena", (120, 120, 120), ["PETG"], "Campinas"),
        ("abs", (250, 250, 250), ["ABS"], "Campinas"),
    ):
        printer = add_printer(client, key, local_id)
        publish(client, printer["printer_id"], city=city)
        client.patch(
            f"/printers/{printer['printer_id']}",
            json={"materials": materials, "build_volume": dict(zip(("x_mm", "y_mm", "z_mm"), volume, strict=True))},
            headers=user("user_fornecedor"),
        )
        ids[local_id] = printer["printer_id"]
    return ids


def test_search_only_returns_real_machines_that_fit(client):
    ids = setup_market(client)
    r = client.post("/copilot", json={"text": "peça de 10 x 8 x 4 cm em PETG em Campinas"}, headers=user(CONSUMER))
    assert r.status_code == 200, r.text
    answer = r.json()
    assert answer["understood_by"] == "regras"
    found = [m["printer"]["printer_id"] for m in answer["matches"]]
    assert found == [ids["pequena"], ids["grande"]]  # mesma cidade primeiro
    assert answer["matches"][0]["url"].endswith(f"/marketplace/maquina/?id={ids['pequena']}")
    assert any("cabe" in reason for reason in answer["matches"][0]["reasons"])
    assert answer["excluded"] == ["1 máquina: não trabalha com PETG"]

    big = client.post("/copilot", json={"text": "peça de 20 x 20 x 20 cm em PETG"}, headers=user(CONSUMER)).json()
    assert [m["printer"]["printer_id"] for m in big["matches"]] == [ids["grande"]]
    assert "1 máquina: a peça não cabe" in big["excluded"]

    pla = client.post("/copilot", json={"text": "peça de 1 x 1 x 1 cm em ABS"}, headers=user(CONSUMER)).json()
    assert pla["excluded"] == ["2 máquinas: não trabalham com ABS"]

    none = client.post("/copilot", json={"text": "peça de 1 x 1 x 1 m em TPU"}, headers=user(CONSUMER)).json()
    assert none["matches"] == [] and "nenhuma máquina" in none["message"]


def test_copilot_uses_llm_when_configured(store, clock):
    settings = Settings(**{**SETTINGS.__dict__, "groq_api_key": "chave-teste"})
    verifier = ClerkVerifier(ISSUER, SETTINGS.clerk_authorized_parties, key_resolver=lambda _t: PRIVATE_KEY.public_key())
    groq = fake_groq(json.dumps({"x_mm": 100, "y_mm": 100, "z_mm": 100, "material": None, "deadline": "2030-01-01"}))
    client = TestClient(create_app(settings, store=store, verifier=verifier, clock=clock, groq_client=groq))
    setup_market(client)
    answer = client.post("/copilot", json={"text": "cubo de 10 cm em ABS até amanhã"}, headers=user(CONSUMER)).json()
    assert answer["understood_by"] == "ia"
    assert answer["need"]["material"] == "ABS"  # o modelo deixou em branco, as regras completaram
    assert answer["need"]["deadline"] == "2026-11-17"  # o modelo disse 2030; o prazo do calendário vale
    assert len(answer["matches"]) == 1


def test_copilot_requires_login_and_has_rate_limit(client):
    assert client.post("/copilot", json={"text": "peça de 1 x 1 x 1 cm"}).status_code == 401
    for _ in range(copilot.RATE_LIMIT):
        assert client.post("/copilot", json={"text": "peça"}, headers=user(CONSUMER)).status_code == 200
    assert client.post("/copilot", json={"text": "peça"}, headers=user(CONSUMER)).status_code == 429


@pytest.mark.parametrize(("dims", "ok"), [((300, 10, 10), False), ((10, 10, 249), True), ((249, 10, 10), True)])
def test_fits_tries_rotations(dims, ok):
    from icn_backend.models import BuildVolume

    class P:
        build_volume = BuildVolume(x_mm=250, y_mm=250, z_mm=250)

    assert copilot.fits(dims, P()) is ok
