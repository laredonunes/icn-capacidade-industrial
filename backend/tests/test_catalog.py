from icn_backend import catalog
from icn_backend.gcode import check
from icn_backend.models import GcodeAnalysis, GcodeBounds

from conftest import MONDAY_10H, agent, user
from helpers import PROVIDER, pair_connector


def test_catalog_has_known_models():
    k1 = catalog.get("creality-k1")
    assert k1 is not None
    assert (k1.build_volume.x_mm, k1.build_volume.y_mm, k1.build_volume.z_mm) == (220, 220, 250)
    assert 0.4 in k1.nozzles_mm and "PLA" in k1.materials
    assert k1.bed.shape == "rect" and k1.bed.x_min == 0
    delta = catalog.get("flsun-v400")
    assert delta.bed.shape == "round" and delta.bed.x_min < 0
    assert len(catalog.catalog().models) > 300
    assert len({m.model_id for m in catalog.catalog().models}) == len(catalog.catalog().models)


def test_match_free_text():
    assert catalog.match("K1").model_id == "creality-k1"
    assert catalog.match("creality  k1-max").model_id == "creality-k1-max"
    assert catalog.match("impressora qualquer") is None


def test_search_ranks_exact_first():
    names = [m.name for m in catalog.search("k1")]
    assert names[0] == "Creality K1"
    assert "Creality K1 Max" in names
    assert all("k1" in catalog.normalize(n).split() or any(w.startswith("k1") for w in catalog.normalize(n).split()) for n in names)
    assert catalog.search("") == []
    assert catalog.search("prusa mk4")[0].name == "Prusa MK4"


def test_delta_bed_is_centered():
    """Na delta a origem é o centro: peça em -50..50 está dentro da mesa."""
    spec = catalog.get("flsun-v400")
    analysis = GcodeAnalysis(
        moves=10, estimated_s=600, estimate_source="fatiador",
        bounds=GcodeBounds(x_min=-50, x_max=50, y_min=-50, y_max=50, z_min=0.2, z_max=30),
    )  # fmt: skip
    end = MONDAY_10H.replace(hour=MONDAY_10H.hour + 2)
    _, warnings = check(analysis, spec.build_volume, MONDAY_10H, end, origin=(spec.bed.x_min, spec.bed.y_min))
    assert not any("fora da área" in w for w in warnings)
    _, warnings = check(analysis, spec.build_volume, MONDAY_10H, end)  # sem catálogo: parece fora
    assert any("fora da área" in w for w in warnings)


def test_api_search_and_detail(client):
    r = client.get("/printer-models", params={"q": "k1 max"})
    assert r.status_code == 200
    assert r.json()[0]["model_id"] == "creality-k1-max"
    assert client.get("/printer-models/creality-k1").json()["build_volume"] == {"x_mm": 220, "y_mm": 220, "z_mm": 250}
    assert client.get("/printer-models/nao-existe").status_code == 404


def test_connector_model_fills_from_catalog(client):
    key = pair_connector(client)
    body = {"local_id": "k1", "name": "Minha K1", "adapter": "creality", "model": "K1"}
    printer = client.put("/agent/printers/k1", json=body, headers=agent(key)).json()
    assert printer["model"] == "Creality K1" and printer["model_id"] == "creality-k1"
    assert printer["build_volume"] == {"x_mm": 220, "y_mm": 220, "z_mm": 250}
    assert printer["nozzle_mm"] == 0.4 and "PETG" in printer["materials"]

    unknown = client.put(
        "/agent/printers/x", json={"local_id": "x", "name": "Caseira", "adapter": "octoprint", "model": "Frankenstein"}, headers=agent(key)
    ).json()
    assert unknown["model"] == "Frankenstein" and unknown["model_id"] is None and unknown["build_volume"] is None


def test_owner_picks_model(client):
    key = pair_connector(client)
    pid = client.put("/agent/printers/p", json={"local_id": "p", "name": "P", "adapter": "octoprint"}, headers=agent(key)).json()["printer_id"]
    r = client.patch(f"/printers/{pid}", json={"model": "Prusa MK4", "model_id": "prusa-mk4"}, headers=user(PROVIDER))
    assert r.status_code == 200 and r.json()["model_id"] == "prusa-mk4"
    r = client.patch(f"/printers/{pid}", json={"model_id": "inventado"}, headers=user(PROVIDER))
    assert r.status_code == 404
