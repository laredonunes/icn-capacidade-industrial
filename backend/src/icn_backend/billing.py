"""Fechamento das reservas de clientes com ERP: pedido de nota, conferência e pagamento."""

from datetime import datetime

from icn_backend import invoices
from icn_backend.erp import Delivery, Webhooks
from icn_backend.models import AT_MACHINE, InvoiceCheck, Reservation, ReservationState
from icn_backend.store import Conflict, Store


def notify(store: Store, webhooks: Webhooks, r: Reservation, event: str, now: datetime) -> list[Delivery]:
    """Avisa o ERP do fornecedor e o do cliente, quem tiver webhook cadastrado."""
    deliveries = []
    for user_id, role in ((r.provider_id, "provider"), (r.consumer_id, "consumer")):
        company = store.get_company(user_id)
        if d := webhooks.send(company.webhook_url, company.webhook_secret, event, webhooks.reservation_data(r, role), now):
            deliveries.append(d)
    return deliveries


def await_invoice(store: Store, webhooks: Webhooks, closed: Reservation, now: datetime) -> Reservation:
    """Recibo válido de cliente com ERP: segura os créditos e pede a NFS-e ao fornecedor."""
    request = invoices.build_request(closed, store.get_company(closed.provider_id), store.get_company(closed.consumer_id), now)
    waiting = closed.model_copy(
        update={"state": ReservationState.AWAITING_INVOICE, "invoice_request": request, "updated_at": now}
    )
    store.save_reservation(waiting, expected=AT_MACHINE)
    notify(store, webhooks, waiting, "invoice.requested", now)
    return waiting


def submit_invoice(
    store: Store, webhooks: Webhooks, r: Reservation, xml: str, source: str, now: datetime
) -> InvoiceCheck:
    """Confere a NFS-e enviada pelo fornecedor; se bater, paga o fornecedor."""
    if r.state is not ReservationState.AWAITING_INVOICE or r.invoice_request is None:
        raise Conflict(f"a reserva não está esperando nota fiscal ('{r.state}')")
    invoice = invoices.parse(xml, now, source)
    problems = invoices.check(invoice, r.invoice_request)
    invoice = invoice.model_copy(update={"accepted": not problems, "problems": problems})
    if problems:
        updated = r.model_copy(update={"invoice": invoice, "updated_at": now})
        store.save_reservation(updated, expected={ReservationState.AWAITING_INVOICE})
        notify(store, webhooks, updated, "invoice.rejected", now)
    else:
        updated = r.model_copy(update={"state": ReservationState.COMPLETED, "invoice": invoice, "updated_at": now})
        store.settle(updated, expected={ReservationState.AWAITING_INVOICE}, pay_provider=True)
        notify(store, webhooks, updated, "invoice.approved", now)
    return InvoiceCheck(accepted=not problems, problems=problems, reservation=updated)
