"""Catálogo público de modelos de impressora, para preencher o cadastro."""

from fastapi import APIRouter, Query

from icn_backend import catalog
from icn_backend.catalog import PrinterModelSpec
from icn_backend.store import NotFound

router = APIRouter(prefix="/printer-models", tags=["público"])


@router.get("")
def search(q: str = Query("", max_length=80), limit: int = Query(20, ge=1, le=50)) -> list[PrinterModelSpec]:
    """Busca por fabricante e nome ('k1 max', 'prusa mk4')."""
    return catalog.search(q, limit)


@router.get("/{model_id}")
def detail(model_id: str) -> PrinterModelSpec:
    spec = catalog.get(model_id)
    if spec is None:
        raise NotFound(f"modelo {model_id} não está no catálogo")
    return spec
