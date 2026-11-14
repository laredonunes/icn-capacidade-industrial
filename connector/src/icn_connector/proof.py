"""Recibo verificável de produção ("prova de execução").

Ao fim de cada job o conector gera um recibo com:
- hash SHA-256 do arquivo executado (G-code);
- hash SHA-256 de toda a telemetria coletada durante o job;
- hash do próprio recibo (receipt_sha256), calculado sobre o JSON canônico;
- assinatura HMAC-SHA256 opcional com o segredo da máquina.

O receipt_sha256 é o valor curto que pode ser registrado on-chain ou usado para
emitir o token de capacidade/produção. Qualquer alteração no recibo muda o hash.

Limite conhecido: HMAC é simétrico (quem verifica precisa do segredo). Para
verificação pública, trocar por assinatura Ed25519/ECDSA com chave da máquina.
"""

import hashlib
import hmac
import json
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel

from icn_connector.models import MachineStatus

Outcome = Literal["completed", "cancelled", "failed"]


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str).encode()


class TelemetryLog:
    """Amostras de telemetria de um job, com hash encadeado."""

    def __init__(self) -> None:
        self.samples = 0
        self._hasher = hashlib.sha256()

    def append(self, status: MachineStatus) -> None:
        self._hasher.update(canonical_json(status.model_dump(mode="json")) + b"\n")
        self.samples += 1

    def digest(self) -> str:
        return self._hasher.copy().hexdigest()


class Receipt(BaseModel):
    version: int = 1
    receipt_id: str
    machine_id: str
    machine_kind: str
    adapter: str
    file_name: str
    file_sha256: str
    started_at: datetime
    finished_at: datetime
    duration_s: float
    outcome: Outcome
    final_progress: float
    telemetry_samples: int
    telemetry_sha256: str
    receipt_sha256: str = ""
    signature: str | None = None

    def payload(self) -> dict[str, Any]:
        """Campos cobertos pelo hash (tudo exceto o hash e a assinatura)."""
        return self.model_dump(mode="json", exclude={"receipt_sha256", "signature"})

    def compute_hash(self) -> str:
        return sha256_hex(canonical_json(self.payload()))


def seal(receipt: Receipt, secret: str = "") -> Receipt:
    """Calcula hash e (se houver segredo) assinatura do recibo."""
    digest = receipt.compute_hash()
    signature = hmac.new(secret.encode(), digest.encode(), hashlib.sha256).hexdigest() if secret else None
    return receipt.model_copy(update={"receipt_sha256": digest, "signature": signature})


def verify(receipt: Receipt, secret: str = "") -> bool:
    if not hmac.compare_digest(receipt.compute_hash(), receipt.receipt_sha256):
        return False
    if secret:
        expected = hmac.new(secret.encode(), receipt.receipt_sha256.encode(), hashlib.sha256).hexdigest()
        return receipt.signature is not None and hmac.compare_digest(expected, receipt.signature)
    return True
