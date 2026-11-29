"""Copiloto de engenharia: pedido em texto livre → máquinas do marketplace que servem.

"Preciso imprimir uma peça de 15 × 8 × 4 cm em PETG perto de Campinas até sexta."

1. Entender: um modelo da Groq transforma o texto em requisitos (JSON). Sem
   chave, com erro ou demora, regras fixas (expressões regulares) fazem o mesmo
   trabalho de forma mais simples.
2. Buscar: código da plataforma, sem modelo, sobre as máquinas publicadas: a peça
   cabe no volume (em qualquer rotação), a máquina tem o material, região,
   online e primeiro horário livre (até o prazo, se houver).
3. Responder: as máquinas e os motivos vêm só do banco. O modelo nunca escolhe
   máquina, preço nem link, então não tem como inventá-los.
"""

import json
import re
import unicodedata
from collections import defaultdict, deque
from datetime import date, datetime, timedelta
from typing import Any

import httpx
from pydantic import BaseModel, Field, ValidationError, field_validator

from icn_backend.models import OPEN_STATES, Printer, PublicPrinter, Slot
from icn_backend.scheduling import TZ, free_slots
from icn_backend.settings import Settings

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_TIMEOUT_S = 8.0
SEARCH_DAYS = 7
MAX_RESULTS = 5
RATE_LIMIT = 20  # pedidos por pessoa por hora (por instância da Lambda)

MATERIALS = {
    "pla": "PLA",
    "petg": "PETG",
    "abs": "ABS",
    "asa": "ASA",
    "tpu": "TPU",
    "nylon": "Nylon",
    "pc": "PC",
    "hips": "HIPS",
    "pva": "PVA",
    "resina": "Resina",
}
UFS = {"AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA", "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO"}
WEEKDAYS = ["segunda", "terca", "quarta", "quinta", "sexta", "sabado", "domingo"]


class Need(BaseModel):
    """O que a pessoa precisa, como a plataforma entendeu."""

    x_mm: float | None = Field(None, gt=0, le=100_000)
    y_mm: float | None = Field(None, gt=0, le=100_000)
    z_mm: float | None = Field(None, gt=0, le=100_000)
    material: str | None = None
    city: str | None = None
    state: str | None = None
    quantity: int | None = Field(None, ge=1, le=10_000)
    deadline: date | None = None

    @field_validator("state")
    @classmethod
    def _uf(cls, value: str | None) -> str | None:
        value = (value or "").strip().upper()
        return value if value in UFS else None

    @field_validator("material")
    @classmethod
    def _material(cls, value: str | None) -> str | None:
        if not value:
            return None
        key = normalize(value)
        if key in ("pa", "pa6", "pa12", "poliamida"):
            return "Nylon"
        return MATERIALS.get(key, value.strip().upper())

    @property
    def dims(self) -> tuple[float, float, float] | None:
        if self.x_mm and self.y_mm and self.z_mm:
            return (self.x_mm, self.y_mm, self.z_mm)
        return None


class Match(BaseModel):
    printer: PublicPrinter
    url: str
    reasons: list[str]
    warnings: list[str]
    next_slot: Slot | None


class CopilotAnswer(BaseModel):
    need: Need
    understood_by: str = Field(description="ia (modelo da Groq) ou regras")
    message: str
    matches: list[Match]
    excluded: list[str] = Field(description="por que outras máquinas ficaram de fora")


class CopilotAsk(BaseModel):
    text: str = Field(min_length=3, max_length=500)


# ---- texto ---------------------------------------------------------------------


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", text.lower()).strip()


_NUM = r"(\d+(?:[.,]\d+)?)"
_UNIT = r"(?:\s*(mm|cm|m)\b)?"
_SEP = r"\s*(?:x|×|\*|por)\s*"
_DIMS = re.compile(_NUM + _UNIT + _SEP + _NUM + _UNIT + _SEP + _NUM + _UNIT)
_FACTOR = {"mm": 1.0, "cm": 10.0, "m": 1000.0}


def _dims(text: str) -> tuple[float, float, float] | None:
    m = _DIMS.search(text.replace("×", " x "))
    if not m:
        return None
    nums = [float(m.group(i).replace(",", ".")) for i in (1, 3, 5)]
    units = [m.group(i) for i in (2, 4, 6)]
    unit = next((u for u in reversed(units) if u), "mm")  # "15 x 8 x 4 cm": a unidade do fim vale para todos
    values = [n * _FACTOR[u or unit] for n, u in zip(nums, units, strict=True)]
    return (values[0], values[1], values[2])


def _deadline(text: str, today: date) -> date | None:
    if m := re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", text):
        day, month = int(m.group(1)), int(m.group(2))
        year = int(m.group(3)) if m.group(3) else today.year
        year += 2000 if year < 100 else 0
        try:
            when = date(year, month, day)
        except ValueError:
            return None
        return when if m.group(3) or when >= today else date(year + 1, month, day)
    if re.search(r"\bhoje\b", text):
        return today
    if re.search(r"\bamanha\b", text):
        return today + timedelta(days=1)
    for i, name in enumerate(WEEKDAYS):
        if re.search(rf"\b{name}(-feira)?\b", text):
            return today + timedelta(days=(i - today.weekday()) % 7 or 7)
    return None


def parse_rules(text: str, cities: list[str], today: date) -> Need:
    """Leitura simples, sem modelo: medidas, material, UF, cidade, quantidade e prazo."""
    plain = normalize(text)
    dims = _dims(plain)
    material = next((MATERIALS[k] for k in MATERIALS if re.search(rf"\b{k}\b", plain)), None)
    state = next((uf for uf in re.findall(r"\b([A-Z]{2})\b", text) if uf in UFS), None)
    city = next((c for c in sorted(cities, key=len, reverse=True) if re.search(rf"\b{re.escape(normalize(c))}\b", plain)), None)
    qty = re.search(r"\b(\d{1,5})\s*(pecas|unidades|un|copias)\b", plain)
    return Need(
        x_mm=dims[0] if dims else None,
        y_mm=dims[1] if dims else None,
        z_mm=dims[2] if dims else None,
        material=material,
        city=city,
        state=state,
        quantity=int(qty.group(1)) if qty else None,
        deadline=_deadline(plain, today),
    )


PROMPT = """Você extrai requisitos de um pedido de impressão 3D escrito em português.
Responda SOMENTE um objeto JSON com estas chaves (use null quando o texto não disser):
- "x_mm", "y_mm", "z_mm": medidas da peça em milímetros (converta cm e m)
- "material": um de PLA, PETG, ABS, ASA, TPU, Nylon, PC, HIPS, PVA, Resina
- "city": cidade, como escrita no texto
- "state": UF com duas letras maiúsculas (deduza da cidade se for óbvio, ex.: Campinas → SP)
- "quantity": número de peças
- "deadline": data limite no formato AAAA-MM-DD; hoje é {today} ({weekday})
Não invente medidas, material ou lugar que o texto não diga."""


def parse_llm(text: str, settings: Settings, today: date, client: httpx.Client | None = None) -> Need | None:
    """Requisitos pelo modelo da Groq; None se não houver chave ou se algo falhar."""
    if not settings.groq_api_key:
        return None
    body = {
        "model": settings.groq_model,
        "temperature": 0,
        "max_tokens": 1000,
        "reasoning_effort": "low",  # modelos que raciocinam: pouco, para responder em ~1 s
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": PROMPT.format(today=today.isoformat(), weekday=WEEKDAYS[today.weekday()])},
            {"role": "user", "content": text},
        ],
    }
    try:
        http = client or httpx.Client(timeout=GROQ_TIMEOUT_S)
        response = http.post(GROQ_URL, json=body, headers={"Authorization": f"Bearer {settings.groq_api_key}"})
        response.raise_for_status()
        data: Any = json.loads(response.json()["choices"][0]["message"]["content"])
        if not isinstance(data, dict):
            return None
        return Need.model_validate({k: data.get(k) for k in Need.model_fields})
    except (httpx.HTTPError, KeyError, IndexError, ValueError, ValidationError):
        return None


def merge(primary: Need | None, fallback: Need) -> Need:
    """Campos que o modelo deixou em branco vêm das regras. O prazo das regras sempre vale:
    contar dias da semana é conta de calendário, e o modelo erra ("até sexta" virava domingo)."""
    if primary is None:
        return fallback
    update = {k: getattr(fallback, k) for k in Need.model_fields if getattr(primary, k) is None}
    if fallback.deadline:
        update["deadline"] = fallback.deadline
    return primary.model_copy(update=update)


# ---- busca ---------------------------------------------------------------------


def fits(dims: tuple[float, float, float], printer: Printer) -> bool | None:
    """A peça cabe no volume em alguma rotação de 90°? None se o volume não é conhecido."""
    v = printer.build_volume
    if v is None:
        return None
    return all(a <= b for a, b in zip(sorted(dims), sorted((v.x_mm, v.y_mm, v.z_mm)), strict=True))


def _fmt_mm(dims: tuple[float, float, float]) -> str:
    return " × ".join(f"{d:g}" for d in dims) + " mm"


def first_slot(printer: Printer, taken, now: datetime, until: date | None) -> Slot | None:
    today = now.astimezone(TZ).date()
    last = min(until, today + timedelta(days=SEARCH_DAYS - 1)) if until else today + timedelta(days=SEARCH_DAYS - 1)
    day = today
    while day <= last:
        if slots := free_slots(day, printer.availability, taken, now):
            return slots[0]
        day += timedelta(days=1)
    return None


def search(store, need: Need, now: datetime, settings: Settings, public) -> tuple[list[Match], list[str]]:
    """`public(printer)` monta a visão da vitrine (online, se emite NFS-e)."""
    dims = need.dims
    skipped: dict[tuple[str, str], int] = defaultdict(int)
    found: list[tuple[tuple, Match]] = []
    for p in store.published_printers():
        if p.price_per_hour is None or p.region is None:
            continue
        reasons, warnings = [], []
        if dims:
            ok = fits(dims, p)
            if ok is False:
                skipped[("a peça não cabe", "a peça não cabe")] += 1
                continue
            if ok:
                v = p.build_volume
                reasons.append(f"cabe: {_fmt_mm(dims)} no volume {v.x_mm}×{v.y_mm}×{v.z_mm} mm")
            else:
                warnings.append("volume da máquina não informado: confira com o envio do arquivo")
        if need.material:
            have = {m.casefold() for m in p.materials}
            if need.material.casefold() not in have:
                skipped[(f"não trabalha com {need.material}", f"não trabalham com {need.material}")] += 1
                continue
            reasons.append(f"trabalha com {need.material}")
        taken = [r for r in store.reservations_for_printer(p.printer_id) if r.state in OPEN_STATES]
        slot = first_slot(p, taken, now, need.deadline)
        if slot is None:
            when = " até o prazo" if need.deadline else " nos próximos 7 dias"
            skipped[("sem horário livre" + when, "sem horário livre" + when)] += 1
            continue
        view: PublicPrinter = public(p)
        region = 2
        if need.city and normalize(p.region.city) == normalize(need.city):
            region = 0
            reasons.append(f"fica em {p.region.city}")
        elif need.state and p.region.state == need.state:
            region = 1
            reasons.append(f"fica em {p.region.state}")
        elif need.city or need.state:
            warnings.append(f"fica em {p.region.city} · {p.region.state}")
        if view.online:
            reasons.append("online agora")
        when = slot.start.astimezone(TZ)
        reasons.append(f"livre a partir de {when:%d/%m às %H:%M}")
        match = Match(
            printer=view,
            url=f"{settings.frontend_url}/marketplace/maquina/?id={p.printer_id}",
            reasons=reasons,
            warnings=warnings,
            next_slot=slot,
        )
        found.append(((region, not view.online, slot.start, p.price_per_hour), match))
    found.sort(key=lambda item: item[0])
    excluded = [f"1 máquina: {one}" if n == 1 else f"{n} máquinas: {many}" for (one, many), n in skipped.items()]
    return [m for _, m in found[:MAX_RESULTS]], excluded


def describe(need: Need) -> str:
    parts = []
    if need.dims:
        parts.append(f"peça de {_fmt_mm(need.dims)}")
    if need.material:
        parts.append(f"em {need.material}")
    if need.quantity:
        parts.append(f"{need.quantity} {'peça' if need.quantity == 1 else 'peças'}")
    if need.city or need.state:
        parts.append("em " + " · ".join(x for x in (need.city, need.state) if x))
    if need.deadline:
        parts.append(f"até {need.deadline:%d/%m}")
    return ", ".join(parts)


def message(need: Need, matches: list[Match], excluded: list[str]) -> str:
    what = describe(need) or "seu pedido"
    if matches:
        n = len(matches)
        return f"Para {what}: {n} {'máquina serve' if n == 1 else 'máquinas servem'}, da mais indicada para a menos."
    if excluded:
        return f"Para {what}, nenhuma máquina publicada serve agora. Veja abaixo o que ficou de fora e tente relaxar um requisito."
    return f"Para {what}, ainda não há máquinas publicadas."


# ---- limite por pessoa ----------------------------------------------------------


class RateLimiter:
    def __init__(self, limit: int = RATE_LIMIT, window_s: float = 3600) -> None:
        self.limit, self.window_s = limit, window_s
        self.calls: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, user_id: str, now_s: float) -> bool:
        calls = self.calls[user_id]
        while calls and now_s - calls[0] > self.window_s:
            calls.popleft()
        if len(calls) >= self.limit:
            return False
        calls.append(now_s)
        return True
