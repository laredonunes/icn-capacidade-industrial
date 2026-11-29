"""Área do consumidor: reservar horário, enviar o G-code, acompanhar e cancelar."""

import uuid

from fastapi import APIRouter
from icn_connector.models import MachineLimits

from icn_backend import catalog, timing
from icn_backend.deps import NowDep, SettingsDep, StoreDep, UserDep
from icn_backend.gcode import GcodeAnalyzer, GcodeRejected, check
from icn_backend.lifecycle import expire_overdue
from icn_backend.models import (
    AT_MACHINE,
    OPEN_STATES,
    Printer,
    Reservation,
    ReservationCreate,
    ReservationCreated,
    ReservationState,
)
from icn_backend.scheduling import ScheduleError, cost, overlaps, validate_slot
from icn_backend.store import Conflict, NotFound, Store

router = APIRouter(prefix="/reservations", tags=["consumidor"])


def _visible(store: Store, reservation_id: str, user_id: str) -> Reservation:
    r = store.get_reservation(reservation_id)
    if user_id not in (r.consumer_id, r.provider_id):
        raise NotFound(f"reserva {reservation_id} não encontrada")
    return r


def _machine_context(printer: Printer) -> tuple[tuple[float, float] | None, MachineLimits | None]:
    """Origem da mesa e limites informados pela máquina, para conferir o G-code.
    A origem vem do catálogo; sem ele, do que a máquina informou."""
    limits = printer.machine.limits if printer.machine else None
    spec = catalog.get(printer.model_id) if printer.model_id else None
    if spec is not None:
        return (spec.bed.x_min, spec.bed.y_min), limits
    if limits is not None:
        return (limits.x_min, limits.y_min), limits
    return None, None


@router.post("", status_code=201)
def create(body: ReservationCreate, user: UserDep, store: StoreDep, settings: SettingsDep, now: NowDep) -> ReservationCreated:
    printer, version = store.get_printer(body.printer_id)
    if not printer.published or printer.price_per_hour is None:
        raise NotFound(f"impressora {body.printer_id} não encontrada")
    validate_slot(body.start, body.end, printer.availability, now)
    open_reservations = [r for r in store.reservations_for_printer(printer.printer_id) if r.state in OPEN_STATES]
    if clash := overlaps(body.start, body.end, open_reservations):
        raise ScheduleError(f"horário ocupado ({clash.start:%H:%M}–{clash.end:%H:%M} UTC)")
    reservation = Reservation(
        reservation_id=uuid.uuid4().hex,
        printer_id=printer.printer_id,
        connector_id=printer.connector_id,
        provider_id=printer.owner_id,
        consumer_id=user.user_id,
        start=body.start,
        end=body.end,
        cost=cost(printer.price_per_hour, body.start, body.end),
        state=ReservationState.BOOKED,
        file_name=body.file_name,
        created_at=now,
        updated_at=now,
    )
    store.book(reservation, version)
    return ReservationCreated(
        reservation=reservation,
        upload_url=store.upload_url(reservation),
        upload_expires_in_s=settings.upload_url_ttl_s,
    )


@router.post("/{reservation_id}/upload-url")
def new_upload_url(reservation_id: str, user: UserDep, store: StoreDep, settings: SettingsDep) -> dict:
    """Nova URL de upload, caso a primeira tenha expirado."""
    r = store.get_reservation(reservation_id)
    if r.consumer_id != user.user_id:
        raise NotFound(f"reserva {reservation_id} não encontrada")
    if r.state is not ReservationState.BOOKED:
        raise Conflict(f"a reserva já está em '{r.state}'")
    return {"upload_url": store.upload_url(r), "upload_expires_in_s": settings.upload_url_ttl_s}


@router.post("/{reservation_id}/submit")
def submit(reservation_id: str, user: UserDep, store: StoreDep, now: NowDep) -> Reservation:
    """Depois do PUT na URL de upload: confere o arquivo e deixa a reserva pronta.

    Lê o G-code e recusa (422, reserva continua esperando outro arquivo) se a peça
    não cabe na mesa ou se o tempo estimado passa do horário reservado."""
    r = store.get_reservation(reservation_id)
    if r.consumer_id != user.user_id:
        raise NotFound(f"reserva {reservation_id} não encontrada")
    if r.state is not ReservationState.BOOKED:
        raise Conflict(f"a reserva já está em '{r.state}'")
    analyzer = GcodeAnalyzer()
    size, digest = store.hash_upload(r, analyzer.feed_bytes)
    printer, _ = store.get_printer(r.printer_id)
    analysis = timing.adjust(analyzer.finish(), printer.timing)
    problems, warnings = check(analysis, printer.build_volume, r.start, r.end, *_machine_context(printer))
    if problems:
        raise GcodeRejected("; ".join(problems))
    ready = r.model_copy(
        update={
            "file_size": size,
            "file_sha256": digest,
            "analysis": analysis.model_copy(update={"warnings": warnings}),
            "state": ReservationState.READY,
            "updated_at": now,
        }
    )
    store.save_reservation(ready, expected={ReservationState.BOOKED})
    return ready


@router.get("")
def mine(user: UserDep, store: StoreDep, now: NowDep) -> list[Reservation]:
    return expire_overdue(store, store.reservations_for_consumer(user.user_id), now)


@router.get("/{reservation_id}")
def get(reservation_id: str, user: UserDep, store: StoreDep, now: NowDep) -> Reservation:
    return expire_overdue(store, [_visible(store, reservation_id, user.user_id)], now)[0]


@router.post("/{reservation_id}/cancel")
def cancel(reservation_id: str, user: UserDep, store: StoreDep, now: NowDep) -> Reservation:
    """Consumidor ou fornecedor cancelam. Antes de a máquina começar, os créditos
    voltam na hora; se já estiver na máquina, ela recebe o pedido no heartbeat."""
    r = _visible(store, reservation_id, user.user_id)
    if r.state in (ReservationState.BOOKED, ReservationState.READY):
        cancelled = r.model_copy(update={"state": ReservationState.CANCELLED, "updated_at": now})
        store.settle(cancelled, expected={r.state}, pay_provider=False)
        return cancelled
    if r.state in AT_MACHINE:
        flagged = r.model_copy(update={"cancel_requested": True, "updated_at": now})
        store.save_reservation(flagged, expected={r.state})
        return flagged
    raise Conflict(f"a reserva já terminou ('{r.state}')")
