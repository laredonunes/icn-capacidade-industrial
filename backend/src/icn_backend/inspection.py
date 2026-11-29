"""Conferência de um G-code guardado no S3 contra uma impressora (e um horário).

Usada no envio para uma reserva já feita (submit), no envio antes de reservar
(/uploads) e na criação da reserva a partir de um arquivo já enviado.
"""

from dataclasses import dataclass
from datetime import datetime

from icn_connector.models import MachineLimits

from icn_backend import catalog, timing
from icn_backend.gcode import GcodeAnalyzer, check
from icn_backend.models import GcodeAnalysis, Printer
from icn_backend.store import Store


@dataclass(frozen=True)
class Inspection:
    size: int
    sha256: str
    analysis: GcodeAnalysis  # com a estimativa corrigida e os avisos
    problems: list[str]


def machine_context(printer: Printer) -> tuple[tuple[float, float] | None, MachineLimits | None]:
    """Origem da mesa e limites informados pela máquina, para conferir o G-code.
    A origem vem do catálogo; sem ele, do que a máquina informou."""
    limits = printer.machine.limits if printer.machine else None
    spec = catalog.get(printer.model_id) if printer.model_id else None
    if spec is not None:
        return (spec.bed.x_min, spec.bed.y_min), limits
    if limits is not None:
        return (limits.x_min, limits.y_min), limits
    return None, None


def inspect(store: Store, key: str, printer: Printer, start: datetime | None, end: datetime | None) -> Inspection:
    analyzer = GcodeAnalyzer()
    size, digest = store.hash_object(key, analyzer.feed_bytes)
    analysis = timing.adjust(analyzer.finish(), printer.timing)
    problems, warnings = check(analysis, printer.build_volume, start, end, *machine_context(printer))
    return Inspection(size, digest, analysis.model_copy(update={"warnings": warnings}), problems)
