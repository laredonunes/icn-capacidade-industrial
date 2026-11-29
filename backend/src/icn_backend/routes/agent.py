"""API do conector (autenticada pela chave icn_ck_ obtida no pareamento).

O conector roda na rede local, atrás do roteador: ele sempre chama a nuvem.
"""

import uuid
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Query, Response
from icn_connector.proof import Receipt
from pydantic import BaseModel

from icn_backend import billing, catalog, timing
from icn_backend.deps import ConnectorDep, NowDep, SettingsDep, StoreDep, WebhooksDep
from icn_backend.models import (
    AT_MACHINE,
    OPEN_STATES,
    AgentJob,
    AgentPrinter,
    BuildVolume,
    Connector,
    Heartbeat,
    HeartbeatReply,
    Printer,
    ReceiptCheck,
    Reservation,
    ReservationState,
)
from icn_backend.receipts import check_receipt, final_state
from icn_backend.store import Conflict, NotFound, Store

router = APIRouter(prefix="/agent", tags=["conector"])


class AgentMe(BaseModel):
    connector: Connector
    printers: list[Printer]


def _by_local_id(store: Store, connector: Connector) -> dict[str, Printer]:
    return {p.local_id: p for p in store.printers_for_connector(connector.connector_id)}


@router.get("/me")
def me(connector: ConnectorDep, store: StoreDep) -> AgentMe:
    return AgentMe(connector=connector, printers=store.printers_for_connector(connector.connector_id))


@router.put("/printers/{local_id}")
def upsert_printer(local_id: str, body: AgentPrinter, connector: ConnectorDep, store: StoreDep, now: NowDep) -> Printer:
    """O conector registra (ou atualiza) uma impressora. Campos que o dono já
    preencheu no site não são sobrescritos."""
    if body.local_id != local_id:
        raise Conflict("local_id do caminho e do corpo diferem")
    existing = _by_local_id(store, connector).get(local_id)
    # ordem: o que o conector mandou > o que a máquina informou > catálogo do modelo
    machine = body.machine
    spec = catalog.match(body.model) if body.model else None
    machine_volume = BuildVolume.from_limits(machine.limits) if machine and machine.limits else None
    build_volume = body.build_volume or machine_volume or (spec.build_volume if spec else None)
    nozzle_mm = (
        body.nozzle_mm
        or (machine.nozzle_mm if machine else None)
        or (0.4 if spec and 0.4 in spec.nozzles_mm else None)
    )
    if existing is None:
        printer = Printer(
            printer_id=uuid.uuid4().hex[:12],
            connector_id=connector.connector_id,
            owner_id=connector.owner_id,
            local_id=local_id,
            name=body.name,
            kind=body.kind,
            adapter=body.adapter,
            model=spec.name if spec else body.model,
            model_id=spec.model_id if spec else None,
            build_volume=build_volume,
            nozzle_mm=nozzle_mm,
            machine=machine,
            materials=spec.materials if spec else [],
            created_at=now,
        )
        store.create_printer(printer)
        return printer
    updated = existing.model_copy(
        update={
            "adapter": body.adapter,
            "kind": body.kind,
            "model": existing.model or (spec.name if spec else body.model),
            "model_id": existing.model_id or (spec.model_id if spec and not existing.model else None),
            "build_volume": existing.build_volume or build_volume,
            "nozzle_mm": existing.nozzle_mm or nozzle_mm,
            "machine": machine or existing.machine,
        }
    )
    store.save_printer(updated)
    return updated


@router.delete("/printers/{local_id}", status_code=204)
def remove_printer(local_id: str, connector: ConnectorDep, store: StoreDep) -> Response:
    printer = _by_local_id(store, connector).get(local_id)
    if printer is None:
        raise NotFound(f"impressora '{local_id}' não está registrada neste conector")
    if any(r.state in OPEN_STATES for r in store.reservations_for_printer(printer.printer_id)):
        raise Conflict("a impressora tem reservas abertas")
    store.delete_printer(printer.printer_id)
    return Response(status_code=204)


@router.post("/heartbeat")
def heartbeat(body: Heartbeat, connector: ConnectorDep, store: StoreDep, now: NowDep) -> HeartbeatReply:
    store.save_connector(connector.model_copy(update={"last_seen": now, "version": body.version}))
    printers = _by_local_id(store, connector)
    for item in body.printers:
        printer = printers.get(item.local_id)
        if printer is not None:
            status = item.status.model_copy(update={"machine_id": printer.printer_id})
            store.update_printer_status(printer.printer_id, status, now)
    to_cancel = [
        r.reservation_id
        for r in store.reservations_for_connector(connector.connector_id)
        if r.cancel_requested and r.state in AT_MACHINE
    ]
    return HeartbeatReply(cancel_reservation_ids=to_cancel)


@router.get("/jobs/next", responses={204: {"description": "nenhum trabalho para agora"}})
def next_job(
    connector: ConnectorDep,
    store: StoreDep,
    settings: SettingsDep,
    now: NowDep,
    ready: Annotated[list[str] | None, Query(description="local_id das impressoras livres agora")] = None,
) -> AgentJob:
    """Próxima reserva pronta cujo horário começou (ou começa em até 2 min).

    Com `ready`, só considera as impressoras que o conector diz estarem livres
    (ex.: uma impressão iniciada direto na tela da máquina a deixa ocupada)."""
    printers = {
        p.printer_id: p
        for p in store.printers_for_connector(connector.connector_id)
        if ready is None or p.local_id in ready
    }
    busy = {r.printer_id for r in store.reservations_for_connector(connector.connector_id) if r.state in AT_MACHINE}
    early = timedelta(seconds=settings.dispatch_early_s)
    candidates = sorted(
        (
            r
            for r in store.reservations_for_connector(connector.connector_id)
            if r.state is ReservationState.READY
            and r.start - early <= now < r.end
            and r.printer_id in printers
            and r.printer_id not in busy
        ),
        key=lambda r: r.start,
    )
    for r in candidates:
        dispatched = r.model_copy(update={"state": ReservationState.DISPATCHED, "updated_at": now})
        try:
            store.save_reservation(dispatched, expected={ReservationState.READY})
        except Conflict:
            continue
        assert r.file_sha256 is not None
        return AgentJob(
            reservation_id=r.reservation_id,
            printer_id=r.printer_id,
            printer_local_id=printers[r.printer_id].local_id,
            file_name=r.file_name,
            file_sha256=r.file_sha256,
            download_url=store.download_url(r),
            ends_at=r.end,
        )
    return Response(status_code=204)  # type: ignore[return-value]


def _connector_reservation(store: Store, reservation_id: str, connector: Connector) -> Reservation:
    r = store.get_reservation(reservation_id)
    if r.connector_id != connector.connector_id:
        raise NotFound(f"reserva {reservation_id} não encontrada")
    return r


@router.post("/jobs/{reservation_id}/started")
def started(reservation_id: str, connector: ConnectorDep, store: StoreDep, now: NowDep) -> Reservation:
    r = _connector_reservation(store, reservation_id, connector)
    running = r.model_copy(update={"state": ReservationState.RUNNING, "updated_at": now})
    store.save_reservation(running, expected={ReservationState.DISPATCHED})
    return running


@router.post("/jobs/{reservation_id}/receipt")
def receipt(
    reservation_id: str, body: Receipt, connector: ConnectorDep, store: StoreDep, webhooks: WebhooksDep, now: NowDep
) -> ReceiptCheck:
    """Recibo válido de trabalho concluído paga o fornecedor (ou, se o cliente exige
    NFS-e, espera a nota); o resto devolve ao consumidor."""
    r = _connector_reservation(store, reservation_id, connector)
    if r.state not in AT_MACHINE:
        raise Conflict(f"a reserva não está na máquina ('{r.state}')")
    problems = check_receipt(body, r)
    state = final_state(body, problems)
    closed = r.model_copy(
        update={
            "state": state,
            "receipt": body,
            "receipt_valid": not problems,
            "receipt_problems": problems,
            "updated_at": now,
        }
    )
    if state is ReservationState.COMPLETED and r.requires_invoice:
        billing.await_invoice(store, webhooks, closed, now)  # cliente com ERP: paga só com a NFS-e
    else:
        store.settle(closed, expected=AT_MACHINE, pay_provider=state is ReservationState.COMPLETED)
    if state is ReservationState.COMPLETED and (sample := timing.sample_from(r, body)):
        printer, _ = store.get_printer(r.printer_id)
        store.save_timing(r.printer_id, timing.add_sample(printer.timing, sample))
    return ReceiptCheck(
        reservation_id=r.reservation_id, printer_id=r.printer_id, valid=not problems, problems=problems, receipt=body
    )
