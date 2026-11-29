"""Catálogo de modelos de impressora (gerado por scripts/import_printer_models.py).

Serve de valor padrão: o dono escolhe o modelo e o cadastro vem preenchido com
mesa, altura, bicos e materiais; o que ele editar depois vale mais que o catálogo.
"""

import json
import re
import unicodedata
from functools import cache
from importlib import resources
from typing import Literal

from pydantic import BaseModel

from icn_backend.models import BuildVolume


class Bed(BaseModel):
    """Área de impressão nas coordenadas da máquina (delta: origem no centro)."""

    shape: Literal["rect", "round"]
    x_min: float
    y_min: float
    x_max: float
    y_max: float


class PrinterModelSpec(BaseModel):
    model_id: str
    vendor: str
    name: str
    build_volume: BuildVolume
    bed: Bed
    nozzles_mm: list[float]
    max_speed_mm_s: float | None = None
    max_accel_mm_s2: float | None = None
    gcode_flavor: str | None = None
    materials: list[str]


class Catalog(BaseModel):
    source: str
    commit: str
    generated_at: str
    models: list[PrinterModelSpec]


def normalize(text: str) -> str:
    """'Creality  K1-Max' -> 'creality k1 max' (sem acento, só letras e números)."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


@cache
def catalog() -> Catalog:
    raw = resources.files("icn_backend").joinpath("data/printer_models.json").read_text(encoding="utf-8")
    return Catalog.model_validate(json.loads(raw))


@cache
def _index() -> dict[str, PrinterModelSpec]:
    return {m.model_id: m for m in catalog().models}


@cache
def _by_name() -> dict[str, list[PrinterModelSpec]]:
    """Nome normalizado, com e sem o fabricante -> modelos."""
    names: dict[str, list[PrinterModelSpec]] = {}
    for m in catalog().models:
        full = normalize(m.name)
        vendor = normalize(m.vendor)
        keys = {full, full.removeprefix(vendor).strip()}
        for key in keys - {""}:
            names.setdefault(key, []).append(m)
    return names


def get(model_id: str) -> PrinterModelSpec | None:
    return _index().get(model_id)


def match(name: str) -> PrinterModelSpec | None:
    """Modelo do catálogo para um nome livre ('K1', 'Creality K1'), se for um só."""
    found = _by_name().get(normalize(name), [])
    return found[0] if len(found) == 1 else None


def search(query: str, limit: int = 20) -> list[PrinterModelSpec]:
    tokens = normalize(query).split()
    if not tokens:
        return []
    exact = normalize(query)
    hits = []
    for m in catalog().models:
        haystack = normalize(f"{m.vendor} {m.name}")
        words = haystack.split()
        # cada termo precisa começar uma palavra ("k1" acha "K1", "K1 Max", não "SK1")
        if all(any(w.startswith(t) for w in words) for t in tokens):
            name = normalize(m.name)
            rank = (name != exact and name.removeprefix(normalize(m.vendor)).strip() != exact, len(name), name)
            hits.append((rank, m))
    hits.sort(key=lambda h: h[0])
    return [m for _, m in hits[:limit]]
