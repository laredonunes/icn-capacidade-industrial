"""Linha de comando: icn-connector serve | status | run ARQUIVO | verify RECIBO."""

import argparse
import asyncio
import logging
import sys
from pathlib import Path

from icn_connector.adapters import AdapterError, build_adapter
from icn_connector.config import Settings
from icn_connector.proof import Receipt, verify
from icn_connector.tracker import JobTracker


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="icn-connector", description="Conector ICN Capacidade Industrial")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("serve", help="sobe a API HTTP do conector")
    sub.add_parser("status", help="mostra o estado atual da máquina")
    run = sub.add_parser("run", help="executa um G-code, espera terminar e imprime o recibo")
    run.add_argument("file", type=Path)
    ver = sub.add_parser("verify", help="confere o hash/assinatura de um recibo JSON")
    ver.add_argument("receipt", type=Path)
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = Settings.from_env()

    match args.cmd:
        case "serve":
            import uvicorn

            from icn_connector.api import create_app

            uvicorn.run(create_app(settings), host=settings.host, port=settings.port)
            return 0
        case "status":
            return asyncio.run(_status(settings))
        case "run":
            return asyncio.run(_run(settings, args.file))
        case "verify":
            receipt = Receipt.model_validate_json(args.receipt.read_text())
            ok = verify(receipt, settings.receipt_secret)
            print("VÁLIDO" if ok else "INVÁLIDO")
            return 0 if ok else 1
    return 2


async def _status(settings: Settings) -> int:
    adapter = build_adapter(settings)
    try:
        print((await adapter.status()).model_dump_json(indent=2))
    finally:
        await adapter.close()
    return 0


async def _run(settings: Settings, file: Path) -> int:
    adapter = build_adapter(settings)
    tracker = JobTracker(
        adapter, settings.receipts_dir, poll_interval_s=settings.poll_interval_s, secret=settings.receipt_secret
    )
    try:
        job = await tracker.submit(file.name, file.read_bytes())
        print(f"job {job.job_id} enviado; acompanhando...", file=sys.stderr)
        receipt = await tracker.wait_for_receipt()
    except AdapterError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1
    finally:
        await adapter.close()
    print(receipt.model_dump_json(indent=2))
    return 0 if receipt.outcome == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
