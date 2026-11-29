"""Calibração do tempo estimado com os recibos de cada impressora.

O fatiador costuma errar de forma consistente numa mesma máquina (aquecimento,
nivelamento, aceleração real). A cada recibo válido de trabalho concluído, a
plataforma guarda a razão tempo real / tempo estimado; a mediana das últimas
razões vira o fator que corrige as próximas estimativas.

- Estimativa do fatiador e cálculo pelos movimentos têm fatores separados (o
  cálculo fica bem abaixo do real, o fatiador nem tanto).
- Só calibra a partir de TIMING_MIN_SAMPLES (models.py) impressões; antes disso, vale a estimativa crua.
- Razões fora de [MIN_RATIO, MAX_RATIO] são descartadas: indicam pausa longa,
  arquivo errado ou relógio estranho, não o ritmo da máquina.
"""

from icn_connector.proof import Receipt

from icn_backend.models import GcodeAnalysis, PrintTiming, Reservation, TimingSample

KEEP = 20  # amostras guardadas por impressora
MIN_ESTIMATE_S = 120  # impressões muito curtas não dizem nada sobre o ritmo
MIN_RATIO, MAX_RATIO = 0.5, 3.0


def sample_from(reservation: Reservation, receipt: Receipt) -> TimingSample | None:
    """Amostra de um recibo válido de trabalho concluído, se servir para calibrar."""
    a = reservation.analysis
    if receipt.outcome != "completed" or a is None or a.estimated_s is None or a.estimate_source is None:
        return None
    if a.estimated_s < MIN_ESTIMATE_S or receipt.duration_s <= 0:
        return None
    ratio = receipt.duration_s / a.estimated_s
    if not MIN_RATIO <= ratio <= MAX_RATIO:
        return None
    return TimingSample(
        reservation_id=reservation.reservation_id,
        source=a.estimate_source,
        slicer=a.slicer,
        estimated_s=a.estimated_s,
        actual_s=round(receipt.duration_s),
        at=receipt.finished_at,
    )


def add_sample(timing: PrintTiming | None, sample: TimingSample) -> PrintTiming:
    samples = [s for s in (timing.samples if timing else []) if s.reservation_id != sample.reservation_id]
    return PrintTiming(samples=[*samples, sample][-KEEP:])


def adjust(analysis: GcodeAnalysis, timing: PrintTiming | None) -> GcodeAnalysis:
    """Preenche adjusted_s com a estimativa corrigida pelo histórico da máquina."""
    if timing is None or analysis.estimated_s is None or analysis.estimate_source is None:
        return analysis
    factor = timing.factor(analysis.estimate_source)
    if factor is None:
        return analysis
    return analysis.model_copy(
        update={
            "adjusted_s": round(analysis.estimated_s * factor),
            "adjust_factor": factor,
            "adjust_samples": len(timing.for_source(analysis.estimate_source)),
        }
    )
