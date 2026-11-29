"""API para o ERP (chave icn_ek_ gerada em Empresa).

O ERP do cliente acompanha as reservas e baixa os dados da nota aprovada; o ERP
do fornecedor descobre as notas a emitir e envia o XML da NFS-e emitida.
"""

from typing import Annotated

from fastapi import APIRouter, Query

from icn_backend import billing
from icn_backend.deps import ErpUserDep, NowDep, StoreDep, WebhooksDep
from icn_backend.models import InvoiceCheck, InvoiceSubmit, ReservationState
from icn_backend.store import NotFound

router = APIRouter(prefix="/erp", tags=["ERP"])


def _role(r, user_id: str) -> str:
    if user_id == r.provider_id:
        return "provider"
    if user_id == r.consumer_id:
        return "consumer"
    raise NotFound(f"reserva {r.reservation_id} não encontrada")


@router.get("/reservations")
def list_reservations(
    user: ErpUserDep,
    store: StoreDep,
    webhooks: WebhooksDep,
    state: Annotated[ReservationState | None, Query(description="ex.: awaiting_invoice")] = None,
    role: Annotated[str | None, Query(pattern="^(provider|consumer)$")] = None,
) -> list[dict]:
    """Reservas da conta, como fornecedor e como cliente (mais recentes primeiro)."""
    found = {}
    if role in (None, "consumer"):
        found |= {r.reservation_id: r for r in store.reservations_for_consumer(user.user_id)}
    if role in (None, "provider"):
        found |= {r.reservation_id: r for r in store.reservations_for_provider(user.user_id)}
    items = sorted(found.values(), key=lambda r: r.start, reverse=True)
    return [webhooks.reservation_data(r, _role(r, user.user_id)) for r in items if state is None or r.state is state]


@router.get("/reservations/{reservation_id}")
def get_reservation(reservation_id: str, user: ErpUserDep, store: StoreDep, webhooks: WebhooksDep) -> dict:
    r = store.get_reservation(reservation_id)
    return webhooks.reservation_data(r, _role(r, user.user_id))


@router.post("/reservations/{reservation_id}/invoice")
def submit_invoice(
    reservation_id: str, body: InvoiceSubmit, user: ErpUserDep, store: StoreDep, webhooks: WebhooksDep, now: NowDep
) -> InvoiceCheck:
    """O ERP do fornecedor envia o XML da NFS-e emitida para a reserva."""
    r = store.get_reservation(reservation_id)
    if _role(r, user.user_id) != "provider":
        raise NotFound(f"reserva {reservation_id} não encontrada")
    return billing.submit_invoice(store, webhooks, r, body.xml, "erp", now)
