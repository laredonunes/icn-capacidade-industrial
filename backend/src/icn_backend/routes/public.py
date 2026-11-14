"""Rotas sem login."""

from fastapi import APIRouter

from icn_backend import __version__
from icn_backend.deps import StoreDep, UserDep
from icn_backend.models import ReceiptCheck
from icn_backend.receipts import check_receipt
from icn_backend.store import NotFound

router = APIRouter(tags=["público"])


@router.get("/health")
def health() -> dict:
    return {"ok": True, "version": __version__}


@router.get("/me")
def me(user: UserDep) -> dict:
    return {"user_id": user.user_id}


@router.get("/public/receipts/{reservation_id}")
def public_receipt(reservation_id: str, store: StoreDep) -> ReceiptCheck:
    """Qualquer pessoa confere o recibo de uma produção."""
    r = store.get_reservation(reservation_id)
    if r.receipt is None:
        raise NotFound("reserva ainda sem recibo")
    problems = check_receipt(r.receipt, r)
    return ReceiptCheck(
        reservation_id=r.reservation_id, printer_id=r.printer_id, valid=not problems, problems=problems, receipt=r.receipt
    )
