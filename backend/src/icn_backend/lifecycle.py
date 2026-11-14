"""Regras de ciclo de vida das reservas que dependem do tempo."""

from datetime import datetime

from icn_backend.models import Reservation, ReservationState
from icn_backend.store import Conflict, Store

NOT_STARTED = {ReservationState.BOOKED, ReservationState.READY}


def expire_overdue(store: Store, reservations: list[Reservation], now: datetime) -> list[Reservation]:
    """Reservas cujo horário acabou sem a máquina ter começado: devolve os créditos.

    Roda sob demanda (quando alguém consulta), o que basta para o volume do
    hackathon e dispensa um agendador. Para escala, trocar por EventBridge.
    """
    result = []
    for r in reservations:
        if r.state in NOT_STARTED and r.end <= now:
            expired = r.model_copy(update={"state": ReservationState.CANCELLED, "updated_at": now})
            try:
                store.settle(expired, expected=NOT_STARTED, pay_provider=False)
                r = expired
            except Conflict:
                r = store.get_reservation(r.reservation_id)  # outra chamada já tratou
        result.append(r)
    return result
