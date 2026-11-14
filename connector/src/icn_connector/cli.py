"""Linha de comando: icn-connector serve | gui | status | run | verify | detect | probe."""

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
    sub.add_parser("gui", help="abre a tela de status")
    det = sub.add_parser("detect", help="descobre qual interface a impressora expõe")
    det.add_argument("host")
    prb = sub.add_parser("probe", help="mostra os campos que a Creality K1 (fábrica) envia na porta 9999")
    prb.add_argument("host")
    prb.add_argument("--seconds", type=float, default=5.0)
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = Settings.from_env()

    match args.cmd:
        case "serve":
            import uvicorn

            from icn_connector.api import create_app

            uvicorn.run(create_app(settings), host=settings.host, port=settings.port)
            return 0
        case "gui":
            from icn_connector.gui.app import main as gui_main

            gui_main()
            return 0
        case "detect":
            from icn_connector.adapters.detect import detect

            found = asyncio.run(detect(args.host))
            for d in found:
                print(f"{d.adapter:10} porta {d.port:5}  {d.detail}")
            if not found:
                print(f"nada encontrado em {args.host}", file=sys.stderr)
            return 0 if found else 1
        case "probe":
            import json

            from icn_connector.adapters.creality import probe

            print(json.dumps(asyncio.run(probe(args.host, seconds=args.seconds)), indent=2, ensure_ascii=False))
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
