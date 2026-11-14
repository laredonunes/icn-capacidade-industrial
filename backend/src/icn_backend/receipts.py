"""Conferência dos recibos que os conectores enviam.

O backend recalcula o hash do recibo e cruza com a reserva que ele mesmo
despachou: mesma impressora, mesmo arquivo (SHA-256 do G-code) e mesma reserva.
A assinatura HMAC do recibo usa um segredo local do conector e não é conferida
aqui; a autenticidade vem da chave do conector usada no envio.
"""

from icn_connector.proof import Receipt

from icn_backend.models import Reservation, ReservationState

_OUTCOME = {
    "completed": ReservationState.COMPLETED,
    "cancelled": ReservationState.CANCELLED,
    "failed": ReservationState.FAILED,
}


def check_receipt(receipt: Receipt, reservation: Reservation) -> list[str]:
    problems: list[str] = []
    if receipt.compute_hash() != receipt.receipt_sha256:
        problems.append("hash do recibo não confere com o conteúdo")
    if receipt.machine_id != reservation.printer_id:
        problems.append(f"recibo emitido pela impressora '{receipt.machine_id}', reserva é da '{reservation.printer_id}'")
    if reservation.file_sha256 and receipt.file_sha256 != reservation.file_sha256:
        problems.append("o arquivo executado não é o arquivo da reserva (SHA-256 diferente)")
    if receipt.receipt_id != reservation.reservation_id:
        problems.append("recibo não corresponde a esta reserva")
    return problems


def final_state(receipt: Receipt, problems: list[str]) -> ReservationState:
    """Recibo inválido nunca paga o fornecedor."""
    if problems:
        return ReservationState.FAILED
    return _OUTCOME[receipt.outcome]
