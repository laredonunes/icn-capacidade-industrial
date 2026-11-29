"""Leitura do G-code enviado: tamanho da peça, tempo estimado e temperaturas.

O arquivo é lido em pedaços (o mesmo fluxo que calcula o sha256), sem carregar
tudo na memória. Duas fontes de tempo, nesta ordem:

1. a estimativa que o fatiador grava em comentário (Cura, Creality Print,
   PrusaSlicer, OrcaSlicer, Bambu Studio, Simplify3D);
2. a soma distância / velocidade de cada movimento. Ignora aceleração, então
   fica abaixo do real: serve só quando o fatiador não deixou estimativa.

Os limites da peça consideram só os movimentos que extrudam, para não contar
a ida da cabeça até a posição de descanso.
"""

import math
import re
from datetime import datetime

from icn_connector.models import MachineLimits

from icn_backend.models import BuildVolume, GcodeAnalysis, GcodeBounds

BINARY_MAGIC = b"GCDE"  # .bgcode da Prusa
WORD = re.compile(r"([A-Z])\s*([-+]?(?:\d+\.?\d*|\.\d+))")
FAST_MOVES = frozenset(("G0", "G1", "G00", "G01"))
GENERATED_BY = re.compile(rb"generated (?:by|with)\s+(.+)", re.IGNORECASE)
CURA_TIME = re.compile(rb"^;\s*TIME:\s*(\d+(?:\.\d+)?)\s*$")
TOTAL_TIME = re.compile(rb"^;.*?total estimated time:\s*([^;]+)", re.IGNORECASE)  # Orca/Bambu: na mesma linha do "model printing time"
NORMAL_TIME = re.compile(rb"^;\s*estimated printing time(?: \(normal mode\))?\s*=\s*(.+)$", re.IGNORECASE)
S3D_TIME = re.compile(rb"^;\s*build time:\s*(.+)$", re.IGNORECASE)
DURATION_PART = re.compile(r"(\d+(?:\.\d+)?)\s*(d|h|m|s)", re.IGNORECASE)


class GcodeRejected(Exception):
    """O arquivo não serve para esta reserva (422)."""


# prioridade das estimativas do fatiador (menor = melhor)
TOTAL, NORMAL, CURA, S3D = range(4)
FIT_TOLERANCE_MM = 5.0  # purga e saia podem encostar na borda
TIGHT_MARGIN = 1.10  # avisa se o tempo estimado + 10% passa do fim da reserva


def parse_duration(text: str) -> int | None:
    """'1d 2h 3m 4s', '2 hours 5 minutes' -> segundos."""
    total = 0.0
    found = False
    for value, unit in DURATION_PART.findall(text):
        found = True
        total += float(value) * {"d": 86400, "h": 3600, "m": 60, "s": 1}[unit.lower()]
    return round(total) if found else None


class GcodeAnalyzer:
    def __init__(self) -> None:
        self._rest = b""
        self._first = True
        self.binary = False
        self.slicer: str | None = None
        self._slicer_estimates: dict[int, int] = {}
        # estado da máquina
        self.pos = [0.0, 0.0, 0.0]
        self.e = 0.0
        self.absolute = True
        self.e_absolute = True
        self.feed = 1500.0  # mm/min, até o arquivo dizer outra coisa
        # resultado
        self.moves = 0
        self.extruding_moves = 0
        self.lo = [math.inf] * 3
        self.hi = [-math.inf] * 3
        self.computed_s = 0.0
        self.max_nozzle = 0
        self.max_bed = 0
        self._chained = False  # último movimento extrudou: posição atual já está nos limites

    # ---- entrada -----------------------------------------------------------

    def feed_bytes(self, chunk: bytes) -> None:
        if self._first and chunk:
            self._first = False
            if chunk.startswith(BINARY_MAGIC):
                self.binary = True
        if self.binary:
            return
        lines = (self._rest + chunk).split(b"\n")
        self._rest = lines.pop()
        for line in lines:
            self._line(line)

    def finish(self) -> GcodeAnalysis:
        if self._rest and not self.binary:
            self._line(self._rest)
            self._rest = b""
        estimate, source = None, None
        if self._slicer_estimates:
            estimate, source = self._slicer_estimates[min(self._slicer_estimates)], "fatiador"
        elif self.moves:
            estimate, source = round(self.computed_s), "calculado"
        bounds = None
        if self.extruding_moves:
            bounds = GcodeBounds(
                x_min=round(self.lo[0], 2), x_max=round(self.hi[0], 2),
                y_min=round(self.lo[1], 2), y_max=round(self.hi[1], 2),
                z_min=round(self.lo[2], 2), z_max=round(self.hi[2], 2),
            )  # fmt: skip
        return GcodeAnalysis(
            binary=self.binary,
            slicer=self.slicer,
            estimated_s=estimate,
            estimate_source=source,
            bounds=bounds,
            moves=self.moves,
            max_nozzle_c=self.max_nozzle or None,
            max_bed_c=self.max_bed or None,
        )

    # ---- linhas --------------------------------------------------------------

    def _line(self, raw: bytes) -> None:
        code, _, comment = raw.partition(b";")
        if comment:
            self._comment(b";" + comment.rstrip(b"\r"))
        code = code.decode("latin-1").strip().upper()
        if not code:
            return
        # caminho rápido para "G1 X.. Y.. E..", que é quase o arquivo todo
        tokens = code.split()
        if tokens[0] in FAST_MOVES:
            try:
                self._move({t[0]: float(t[1:]) for t in tokens[1:]})
                return
            except (ValueError, IndexError):
                pass  # "G1X10Y10", checksum etc.: vai pelo caminho geral
        words = WORD.findall(code)
        if not words:
            return
        letter, number = words[0]
        if letter == "N" and len(words) > 1:  # número de linha
            letter, number = words[1]
            words = words[1:]
        cmd = letter + number.split(".")[0].lstrip("+")
        args = {k: float(v) for k, v in words[1:]}
        if cmd in ("G0", "G1"):
            self._move(args)
        elif cmd in ("G2", "G3"):
            self._arc(args, clockwise=cmd == "G2")
        elif cmd == "G90":
            self.absolute = self.e_absolute = True
        elif cmd == "G91":
            self.absolute = self.e_absolute = False
        elif cmd == "M82":
            self.e_absolute = True
        elif cmd == "M83":
            self.e_absolute = False
        elif cmd == "G92":
            self._chained = False
            for i, axis in enumerate("XYZ"):
                if axis in args:
                    self.pos[i] = args[axis]
            if "E" in args:
                self.e = args["E"]
        elif cmd == "G28":
            self._chained = False
            homed = [i for i, axis in enumerate("XYZ") if axis in args] or [0, 1, 2]
            for i in homed:
                self.pos[i] = 0.0
        elif cmd == "G4":
            self.computed_s += args.get("P", 0.0) / 1000 + args.get("S", 0.0)
        elif cmd in ("M104", "M109"):
            self.max_nozzle = max(self.max_nozzle, round(args.get("S", args.get("R", 0.0))))
        elif cmd in ("M140", "M190"):
            self.max_bed = max(self.max_bed, round(args.get("S", args.get("R", 0.0))))

    def _comment(self, comment: bytes) -> None:
        if self.slicer is None and (m := GENERATED_BY.search(comment)):
            self.slicer = m.group(1).decode("utf-8", "replace").strip()[:80]
        if not comment[1:].lstrip()[:1].isalpha():
            return
        for priority, pattern in ((TOTAL, TOTAL_TIME), (NORMAL, NORMAL_TIME), (CURA, CURA_TIME), (S3D, S3D_TIME)):
            if priority in self._slicer_estimates or not (m := pattern.match(comment)):
                continue
            text = m.group(1).decode("utf-8", "replace")
            seconds = round(float(text)) if priority == CURA else parse_duration(text)
            if seconds:
                self._slicer_estimates[priority] = seconds

    # ---- movimentos ----------------------------------------------------------

    def _target(self, args: dict[str, float]) -> list[float]:
        x, y, z = self.pos
        get = args.get
        if self.absolute:
            return [get("X", x), get("Y", y), get("Z", z)]
        return [x + get("X", 0.0), y + get("Y", 0.0), z + get("Z", 0.0)]

    def _e_delta(self, args: dict[str, float]) -> float:
        if "E" not in args:
            return 0.0
        if not self.e_absolute:
            return args["E"]
        delta, self.e = args["E"] - self.e, args["E"]
        return delta

    def _include(self, point: list[float]) -> None:
        lo, hi = self.lo, self.hi
        x, y, z = point
        if x < lo[0]:
            lo[0] = x
        if x > hi[0]:
            hi[0] = x
        if y < lo[1]:
            lo[1] = y
        if y > hi[1]:
            hi[1] = y
        if z < lo[2]:
            lo[2] = z
        if z > hi[2]:
            hi[2] = z

    def _move(self, args: dict[str, float]) -> None:
        if "F" in args and args["F"] > 0:
            self.feed = args["F"]
        target = self._target(args)
        e_delta = self._e_delta(args)
        extrudes = e_delta > 1e-9
        distance = math.dist(self.pos, target) or abs(e_delta)  # só extrusora: retração
        self.moves += 1
        self.computed_s += distance / (self.feed / 60)
        if extrudes:
            self.extruding_moves += 1
            if not self._chained:  # o início é o fim do movimento anterior, já contado
                self._include(self.pos)
            self._include(target)
        self._chained = extrudes
        self.pos = target

    def _arc(self, args: dict[str, float], clockwise: bool) -> None:
        if "F" in args and args["F"] > 0:
            self.feed = args["F"]
        start, target = self.pos, self._target(args)
        extrudes = self._e_delta(args) > 1e-9
        self._chained = extrudes  # o arco sempre inclui o ponto final quando extruda
        self.moves += 1
        if "I" not in args and "J" not in args:  # forma com R: conta como reta
            self.computed_s += math.dist(start, target) / (self.feed / 60)
            if extrudes:
                self.extruding_moves += 1
                self._include(start)
                self._include(target)
            self.pos = target
            return
        cx, cy = start[0] + args.get("I", 0.0), start[1] + args.get("J", 0.0)
        radius = math.hypot(start[0] - cx, start[1] - cy)
        a0 = math.atan2(start[1] - cy, start[0] - cx)
        a1 = math.atan2(target[1] - cy, target[0] - cx)
        sweep = (a0 - a1) if clockwise else (a1 - a0)
        sweep %= 2 * math.pi
        if sweep < 1e-9:
            sweep = 2 * math.pi  # mesmo ponto de início e fim = círculo inteiro
        self.computed_s += math.hypot(radius * sweep, target[2] - start[2]) / (self.feed / 60)
        if extrudes:
            self.extruding_moves += 1
            self._include(start)
            self._include(target)
            # extremos do círculo (0°, 90°, 180°, 270°) que ficam dentro do arco
            for k in range(4):
                angle = k * math.pi / 2
                offset = ((a0 - angle) if clockwise else (angle - a0)) % (2 * math.pi)
                if offset <= sweep:
                    self._include([cx + radius * math.cos(angle), cy + radius * math.sin(angle), target[2]])
        self.pos = target


# ---- conferência contra a impressora e a reserva ------------------------------


def fmt_duration(seconds: int) -> str:
    hours, rest = divmod(round(seconds), 3600)
    minutes = rest // 60
    if hours and minutes:
        return f"{hours}h{minutes:02d}"
    return f"{hours}h" if hours else f"{max(minutes, 1)} min"


def _beyond_limits(b: GcodeBounds, limits: MachineLimits) -> list[str]:
    tol = FIT_TOLERANCE_MM if limits.kind == "printable" else 1.0  # movimento: limite físico
    out = []
    for axis, lo, hi, lim_lo, lim_hi in (
        ("X", b.x_min, b.x_max, limits.x_min, limits.x_max),
        ("Y", b.y_min, b.y_max, limits.y_min, limits.y_max),
        ("Z", b.z_min, b.z_max, limits.z_min, limits.z_max),
    ):
        if lo < lim_lo - tol or hi > lim_hi + tol:
            out.append(f"{axis} de {lo:.0f} a {hi:.0f} mm (máquina: {lim_lo:.0f} a {lim_hi:.0f})")
    return out


def slicer_name(slicer: str) -> str:
    """'PrusaSlicer 2.7.1 on 2024-...' -> 'PrusaSlicer'; 'Cura_SteamEngine 5.6' -> 'Cura'."""
    name = slicer.split()[0]
    return "Cura" if name.lower().startswith("cura") else name


def check(
    analysis: GcodeAnalysis,
    volume: BuildVolume | None,
    start: datetime | None,
    end: datetime | None,
    origin: tuple[float, float] | None = None,
    limits: MachineLimits | None = None,
) -> tuple[list[str], list[str]]:
    """Devolve (problemas, avisos). Problemas impedem a reserva de seguir.

    - `origin`: canto da área nas coordenadas da máquina (deltas: origem no
      centro); sem ele, a área começa em 0,0.
    - `limits`: o que a própria máquina informou. Passar desses limites é
      recusa, mesmo sem volume cadastrado: a máquina não alcança.
    - sem `start`/`end` (arquivo enviado antes de escolher o horário), o tempo
      não é comparado com a reserva."""
    problems: list[str] = []
    warnings: list[str] = []

    if analysis.binary:
        return ["G-code binário (.bgcode) não é aceito: exporte o G-code em texto no fatiador"], []
    if not analysis.moves:
        return ["o arquivo não tem movimentos de G-code: confira se enviou o arquivo fatiado"], []

    b = analysis.bounds
    beyond = _beyond_limits(b, limits) if b is not None and limits is not None else []
    if beyond:
        kind = "os limites de movimento" if limits.kind == "travel" else "a área de impressão"
        problems.append(f"a peça passa {kind} informados pela máquina: " + ", ".join(beyond))
    if b is None:
        warnings.append("o arquivo não extruda material: confira se é o G-code da peça")
    elif volume is None and limits is None:
        warnings.append("a impressora não informou o volume de impressão: não deu para conferir se a peça cabe")
    elif volume is not None:
        size = (b.x_max - b.x_min, b.y_max - b.y_min, b.z_max)
        limits = (volume.x_mm, volume.y_mm, volume.z_mm)
        too_big = [
            f"{axis} {value:.0f} mm (máx. {limit})"
            for axis, value, limit in zip("XYZ", size, limits, strict=True)
            if value > limit + FIT_TOLERANCE_MM
        ]
        if too_big:
            problems.append(
                f"a peça não cabe na mesa ({volume.x_mm}×{volume.y_mm}×{volume.z_mm} mm): " + ", ".join(too_big)
            )
        else:
            x0, y0 = origin or (0.0, 0.0)
            outside = (
                b.x_min < x0 - FIT_TOLERANCE_MM
                or b.y_min < y0 - FIT_TOLERANCE_MM
                or b.x_max > x0 + volume.x_mm + FIT_TOLERANCE_MM
                or b.y_max > y0 + volume.y_mm + FIT_TOLERANCE_MM
            )
            if outside:
                warnings.append(
                    "a peça cabe, mas está posicionada fora da área da mesa: confira se o fatiador usou o perfil desta impressora"
                )

    window = (end - start).total_seconds() if start and end else None
    raw = analysis.estimated_s
    if raw is None:
        warnings.append("não deu para estimar o tempo de impressão")
    else:
        if analysis.estimate_source == "fatiador":
            who = slicer_name(analysis.slicer) if analysis.slicer else "fatiador"
            source = f"pelo {who}"
        else:
            who, source = "cálculo pelos movimentos", "pelos movimentos (aproximado)"
        # com histórico, vale a estimativa corrigida pelo ritmo real desta máquina
        estimate = analysis.adjusted_s or raw
        if analysis.adjusted_s:
            source = f"pelo histórico desta máquina ({who}: {fmt_duration(raw)})"
        if window is None:
            pass
        elif estimate > window:
            problems.append(
                f"a impressão está estimada em {fmt_duration(estimate)} {source}, "
                f"mas a reserva tem {fmt_duration(round(window))}: reserve mais tempo"
            )
        elif estimate * TIGHT_MARGIN > window:
            warnings.append(
                f"tempo apertado: estimativa de {fmt_duration(estimate)} para uma reserva de {fmt_duration(round(window))}"
            )
        if analysis.estimate_source == "calculado" and not analysis.adjusted_s:
            warnings.append("o fatiador não gravou estimativa de tempo: o cálculo pelos movimentos fica abaixo do real")
    return problems, warnings


SLOT_S = 1800


def needed_seconds(analysis: GcodeAnalysis) -> int | None:
    """Tempo que a reserva precisa cobrir: a estimativa corrigida, se houver."""
    return analysis.adjusted_s or analysis.estimated_s


def suggested_slots(analysis: GcodeAnalysis) -> int | None:
    """Blocos de 30 min que cobrem o tempo necessário com a folga de 10%."""
    needed = needed_seconds(analysis)
    return max(1, math.ceil(needed * TIGHT_MARGIN / SLOT_S)) if needed else None
