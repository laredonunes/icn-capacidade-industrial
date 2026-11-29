"""Linha de comando: icn-connector gui | pair | agent | printers | serve | status | run | verify | detect | probe."""

import argparse
import dataclasses
import asyncio
import logging
import sys
from pathlib import Path

from icn_connector.adapters import AdapterError, build_adapter
from icn_connector.config import Settings, cloud_api_url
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
    sub.add_parser("gui", help="abre a tela do conector")
    pr = sub.add_parser("pair", help="liga este conector à sua conta na plataforma")
    pr.add_argument("--cloud-url", default="", help="endereço da API da plataforma")
    sub.add_parser("unpair", help="desliga este conector da conta (apaga a chave local)")
    sub.add_parser("agent", help="roda as impressoras do config.json e sincroniza com a plataforma (sem tela)")
    sub.add_parser("printers", help="lista as impressoras do config.json")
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
        case "pair":
            return asyncio.run(_pair(args.cloud_url))
        case "unpair":
            from icn_connector.config import delete_credentials

            delete_credentials()
            print("conector desligado da conta")
            return 0
        case "agent":
            return _agent()
        case "printers":
            from icn_connector.config import CONFIG_PATH

            for p in Settings.load(CONFIG_PATH).printers:
                print(f"{p.local_id:24} {p.adapter:10} {p.address:22} {p.name}")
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


async def _pair(cloud_url: str) -> int:
    from icn_connector.cloud import CloudError, pair
    from icn_connector.config import CONFIG_PATH, save_credentials

    settings = Settings.load(CONFIG_PATH)
    url = cloud_api_url(cloud_url or settings.cloud_url)
    if not url:
        print("informe o endereço da plataforma: icn-connector pair --cloud-url https://...", file=sys.stderr)
        return 2

    def show(start: dict) -> None:
        print(f"\nAbra {start['verification_url']}\ne confirme o código:  {start['user_code']}\n", flush=True)

    try:
        creds = await pair(url, show)
    except CloudError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1
    save_credentials(creds)
    if settings.cloud_url != url:
        dataclasses.replace(settings, cloud_url=url).save(CONFIG_PATH)
    print(f"conector {creds.connector_id} ligado à conta")
    return 0


def _agent() -> int:
    import secrets
    import signal
    import threading

    from icn_connector.config import CONFIG_PATH, PrinterConfig, load_credentials
    from icn_connector.runtime import Runtime

    settings = Settings.load(CONFIG_PATH)
    if not settings.receipt_secret:
        settings = dataclasses.replace(settings, receipt_secret=secrets.token_hex(32))
        settings.save(CONFIG_PATH)
    if not settings.printers:
        demo = PrinterConfig(local_id="simulador", name="Simulador", adapter="simulator")
        settings = dataclasses.replace(settings, printers=(demo,))
        settings.save(CONFIG_PATH)
        print(f"nenhuma impressora em {CONFIG_PATH}; criei um simulador", file=sys.stderr)
    creds = load_credentials()
    if creds is None:
        print("conector não está ligado a uma conta (rode `icn-connector pair`); só monitorando", file=sys.stderr)
    runtime = Runtime()
    runtime.start(settings, creds).result(timeout=30)
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    while not stop.wait(30):
        cloud = runtime.cloud
        if cloud is not None:
            state = "online" if cloud.online else f"offline ({cloud.last_error})"
            logging.getLogger("icn_connector.agent").info("plataforma: %s; recibos na fila: %d", state, len(cloud.pending))
    runtime.shutdown()
    return 0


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
