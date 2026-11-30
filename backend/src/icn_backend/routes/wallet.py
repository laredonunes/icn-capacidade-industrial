"""Carteira de créditos: unidades pré-pagas de reserva de hora-máquina.

Créditos são comprados e gastos em reservas; não rendem nem são negociáveis.
A compra é simulada nesta versão (PAYMENTS_MODE=simulated). O próximo passo é
um Pix de teste: o backend cria a cobrança e credita no webhook de pagamento.
"""

import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from icn_backend.deps import SettingsDep, StoreDep, UserDep
from icn_backend.models import LedgerEntry, Purchase, Wallet

router = APIRouter(prefix="/wallet", tags=["carteira"])


class WalletView(BaseModel):
    wallet: Wallet
    entries: list[LedgerEntry]


@router.get("")
def wallet(user: UserDep, store: StoreDep) -> WalletView:
    return WalletView(wallet=store.get_wallet(user.user_id), entries=store.ledger(user.user_id))


@router.post("/purchase")
def purchase(body: Purchase, user: UserDep, store: StoreDep, settings: SettingsDep) -> WalletView:
    if settings.payments_mode != "simulated":
        raise HTTPException(501, "pagamento real ainda não implementado")
    store.purchase(user.user_id, body.credits, reference=f"simulado-{uuid.uuid4().hex[:8]}")
    return wallet(user, store)
