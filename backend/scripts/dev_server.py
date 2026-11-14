"""Backend local para desenvolver o front, sem conta AWS.

Sobe um moto server (DynamoDB + S3 falsos, em memória) e a API em
http://127.0.0.1:8000. O login continua sendo o Clerk de verdade (instância de
teste), então é preciso a publishable key:

    CLERK_PUBLISHABLE_KEY=pk_test_... uv run python scripts/dev_server.py

Os dados somem quando o processo termina. O conector conversa com esta API com
`icn-connector pair --cloud-url http://127.0.0.1:8000` (ou pelo app).

`--seed <pasta>` cria um fornecedor de demonstração com um conector e três
máquinas publicadas, e grava em <pasta> a configuração de um conector com
simuladores. Para mantê-las online:

    ICN_HOME=<pasta> uv run --project ../connector icn-connector agent

`--owner user_...` liga as máquinas de demonstração a uma conta real do Clerk
(o id aparece em /me), para ver a área do fornecedor com dados.
"""

import argparse
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

import os
import sys

MOTO_PORT = int(os.environ.get("MOTO_PORT", "5055"))
API_PORT = int(os.environ.get("API_PORT", "8000"))


DEMO = [
    # local_id, nome, tipo, modelo, cidade, UF, preço, materiais, volume, descrição
    ("k1-oficina", "Creality K1 · Oficina Mooca", "printer_3d", "Creality K1", "São Paulo", "SP", 12, ["PLA", "PETG", "ABS"], (220, 220, 250), "Impressão rápida até 600 mm/s. Bom para protótipos e peças funcionais."),
    ("ender-3", "Ender 3 V3 · Lab Campinas", "printer_3d", "Creality Ender 3 V3", "Campinas", "SP", 6, ["PLA", "TPU"], (220, 220, 250), "Peças simples e flexíveis em TPU."),
    ("cnc-router", "Router CNC 3018 · Marcenaria", "cnc", "CNC 3018 Pro", "Rio de Janeiro", "RJ", 20, ["MDF", "Acrílico", "Alumínio"], (300, 180, 45), "Gravação e corte em MDF, acrílico e alumínio fino."),
]


def seed(settings, folder: Path, owner: str) -> None:
    from icn_backend.auth import hash_secret, new_connector_key
    from icn_backend.models import BuildVolume, Connector, Printer, Region, Window
    from icn_backend.store import Store

    store, now = Store(settings), datetime.now(UTC)
    device_hash = hash_secret(uuid.uuid4().hex)
    store.create_pairing(device_hash, "DEMO0000", 600)
    store.confirm_pairing(device_hash, owner, "Oficina de demonstração")
    connector = Connector(connector_id=uuid.uuid4().hex[:12], owner_id=owner, name="Oficina de demonstração", created_at=now)
    key, key_hash = new_connector_key(connector.connector_id)
    store.deliver_pairing(device_hash, connector, key_hash)
    week = [Window(weekday=d, start="07:00", end="23:00") for d in range(7)]
    printers = []
    for local_id, name, kind, model, city, uf, price, materials, (x, y, z), desc in DEMO:
        store.create_printer(
            Printer(
                printer_id=uuid.uuid4().hex[:12], connector_id=connector.connector_id, owner_id=owner,
                local_id=local_id, name=name, kind=kind, adapter="simulator", model=model,
                build_volume=BuildVolume(x_mm=x, y_mm=y, z_mm=z), materials=materials, nozzle_mm=0.4 if kind == "printer_3d" else None,
                description=desc, price_per_hour=price, region=Region(city=city, state=uf), availability=week,
                published=True, created_at=now,
            )
        )
        printers.append({"local_id": local_id, "name": name, "adapter": "simulator", "kind": kind, "sim_speed": 20.0})
    folder.mkdir(parents=True, exist_ok=True)
    api = f"http://127.0.0.1:{API_PORT}"
    (folder / "config.json").write_text(json.dumps({"printers": printers, "cloud_url": api, "receipts_dir": str(folder / "receipts")}, indent=2))
    creds = folder / "credentials.json"
    creds.write_text(json.dumps({"connector_id": connector.connector_id, "connector_key": key, "cloud_url": api, "owner_id": owner}))
    creds.chmod(0o600)
    print(f"demo: 3 máquinas publicadas (dono {owner}); conector em {folder}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=Path, help="cria dados de demonstração e um conector nesta pasta")
    parser.add_argument("--owner", default="demo_fornecedor", help="id Clerk do dono das máquinas de demonstração")
    args = parser.parse_args()
    if not os.environ.get("CLERK_PUBLISHABLE_KEY") and not os.environ.get("CLERK_ISSUER"):
        print("defina CLERK_PUBLISHABLE_KEY (pk_test_...) para validar o login", file=sys.stderr)
        return 2
    from moto.server import ThreadedMotoServer

    server = ThreadedMotoServer(ip_address="127.0.0.1", port=MOTO_PORT)
    server.start()
    endpoint = f"http://127.0.0.1:{MOTO_PORT}"
    os.environ.update(
        {
            "AWS_ACCESS_KEY_ID": "local",
            "AWS_SECRET_ACCESS_KEY": "local",
            "AWS_DEFAULT_REGION": "sa-east-1",
            "ICN_AWS_ENDPOINT_URL": endpoint,
            "TABLE_PREFIX": "icn-local",
            "GCODE_BUCKET": "icn-local-gcode",
        }
    )
    os.environ.setdefault("CORS_ORIGINS", "http://localhost:3000,http://localhost:4000,https://laredonunes.github.io")
    os.environ.setdefault("FRONTEND_URL", "http://localhost:3000")
    os.environ.setdefault("CLERK_AUTHORIZED_PARTIES", os.environ["CORS_ORIGINS"])
    for var in ("AWS_PROFILE", "AWS_SESSION_TOKEN", "AWS_SHARED_CREDENTIALS_FILE"):
        os.environ.pop(var, None)

    import uvicorn

    from icn_backend.main import create_app
    from icn_backend.settings import Settings
    from icn_backend.store import create_resources

    settings = Settings.from_env()
    create_resources(settings)
    if args.seed:
        seed(settings, args.seed, args.owner)
    print(f"API local em http://127.0.0.1:{API_PORT}  (AWS falsa em {endpoint})", flush=True)
    try:
        uvicorn.run(create_app(settings), host="127.0.0.1", port=API_PORT)
    finally:
        server.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
