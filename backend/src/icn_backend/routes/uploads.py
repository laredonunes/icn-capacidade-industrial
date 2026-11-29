"""Envio do G-code antes de reservar: a pessoa vê o tempo e se a peça cabe na
mesa antes de escolher o horário. O arquivo expira em 1 dia se não virar reserva."""

import uuid

from fastapi import APIRouter, Path

from icn_backend.deps import SettingsDep, StoreDep, UserDep
from icn_backend.gcode import needed_seconds, suggested_slots
from icn_backend.inspection import inspect
from icn_backend.models import UploadCheck, UploadCheckRequest, UploadCreated
from icn_backend.store import NotFound

router = APIRouter(prefix="/uploads", tags=["consumidor"])
UploadId = Path(pattern=r"^[0-9a-f]{32}$")


@router.post("", status_code=201)
def start(user: UserDep, store: StoreDep, settings: SettingsDep) -> UploadCreated:
    """URL para enviar o arquivo (PUT direto no S3)."""
    upload_id = uuid.uuid4().hex
    return UploadCreated(
        upload_id=upload_id,
        upload_url=store.pre_upload_url(user.user_id, upload_id),
        upload_expires_in_s=settings.upload_url_ttl_s,
    )


@router.post("/{upload_id}/check")
def check_upload(body: UploadCheckRequest, user: UserDep, store: StoreDep, upload_id: str = UploadId) -> UploadCheck:
    """Confere o arquivo contra a impressora: cabe na mesa? quanto tempo reservar?"""
    printer, _ = store.get_printer(body.printer_id)
    if not printer.published:
        raise NotFound(f"impressora {body.printer_id} não encontrada")
    found = inspect(store, store.upload_key(user.user_id, upload_id), printer, None, None)
    return UploadCheck(
        file_size=found.size,
        file_sha256=found.sha256,
        analysis=found.analysis,
        problems=found.problems,
        needed_s=needed_seconds(found.analysis),
        suggested_slots=suggested_slots(found.analysis),
    )
