"""Integração com ERP: chave de API e webhooks.

- Chave do ERP: `icn_ek_<id da conta em hex>_<segredo>`, gerada pela pessoa em
  Empresa e mostrada uma única vez. O backend guarda só o SHA-256 do segredo.
- Webhooks: POST JSON para a URL cadastrada em Empresa, assinado com
  HMAC-SHA256 do segredo do webhook sobre "<timestamp>.<corpo>". Entrega de
  melhor esforço (uma tentativa, 3 s): o ERP deve também consultar
  GET /erp/reservations para não depender só do aviso.
"""

import hashlib
import hmac
import json
import secrets
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

import httpx
from pydantic import BaseModel

from icn_backend.auth import AuthError, hash_secret
from icn_backend.invoices import amount_brl, reference
from icn_backend.models import Reservation

ERP_KEY_PREFIX = "icn_ek_"
WEBHOOK_TIMEOUT_S = 3.0

EVENTS = {
    "invoice.requested": "recibo válido: o fornecedor precisa emitir a NFS-e",
    "invoice.approved": "NFS-e conferida: pagamento liberado ao fornecedor",
    "invoice.rejected": "NFS-e recusada na conferência: a reserva espera uma nota correta",
    "ping": "teste da URL do webhook",
}


# ---- chave -------------------------------------------------------------------


def new_erp_key(user_id: str) -> tuple[str, str]:
    """Devolve (chave completa, hash do segredo para guardar)."""
    secret = secrets.token_hex(24)
    return f"{ERP_KEY_PREFIX}{user_id.encode().hex()}_{secret}", hash_secret(secret)


def parse_erp_key(key: str) -> tuple[str, str]:
    if not key.startswith(ERP_KEY_PREFIX):
        raise AuthError("chave de ERP inválida")
    owner_hex, sep, secret = key[len(ERP_KEY_PREFIX) :].partition("_")
    try:
        user_id = bytes.fromhex(owner_hex).decode()
    except ValueError as exc:
        raise AuthError("chave de ERP inválida") from exc
    if not sep or not user_id or not secret:
        raise AuthError("chave de ERP inválida")
    return user_id, secret


def new_webhook_secret() -> str:
    return f"whsec_{secrets.token_hex(24)}"


# ---- webhooks ----------------------------------------------------------------


def sign(secret: str, timestamp: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()


class Delivery(BaseModel):
    event: str
    url: str
    delivered: bool
    status_code: int | None = None
    error: str | None = None


class Notifier(Protocol):
    def post(self, url: str, body: bytes, headers: dict[str, str]) -> int: ...


class HttpNotifier:
    def post(self, url: str, body: bytes, headers: dict[str, str]) -> int:
        return httpx.post(url, content=body, headers=headers, timeout=WEBHOOK_TIMEOUT_S).status_code


@dataclass
class Webhooks:
    notifier: Notifier
    frontend_url: str

    def send(self, url: str | None, secret: str | None, event: str, data: dict[str, Any], now: datetime) -> Delivery | None:
        if not url or not secret:
            return None
        payload = {"id": f"evt_{uuid.uuid4().hex}", "event": event, "created_at": now.isoformat(), "data": data}
        body = json.dumps(payload, ensure_ascii=False, default=str).encode()
        timestamp = str(int(time.time()))
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "icn-capacidade-industrial-webhook",
            "X-ICN-Event": event,
            "X-ICN-Timestamp": timestamp,
            "X-ICN-Signature": sign(secret, timestamp, body),
        }
        try:
            status = self.notifier.post(url, body, headers)
        except Exception as exc:  # noqa: BLE001 - o aviso nunca derruba a operação principal
            return Delivery(event=event, url=url, delivered=False, error=type(exc).__name__)
        return Delivery(event=event, url=url, delivered=200 <= status < 300, status_code=status)

    def reservation_data(self, r: Reservation, role: str) -> dict[str, Any]:
        return {
            "role": role,
            "reservation_id": r.reservation_id,
            "reference": reference(r),
            "state": r.state.value,
            "printer_id": r.printer_id,
            "start": r.start.isoformat(),
            "end": r.end.isoformat(),
            "cost_credits": r.cost,
            "amount_brl": amount_brl(r),
            "receipt_url": f"{self.frontend_url}/recibos/ver/?id={r.reservation_id}",
            "receipt_sha256": r.receipt.receipt_sha256 if r.receipt else None,
            "invoice_request": r.invoice_request.model_dump(mode="json") if r.invoice_request else None,
            "invoice": r.invoice.model_dump(mode="json") if r.invoice else None,
        }
