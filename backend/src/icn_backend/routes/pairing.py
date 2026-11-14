"""Pareamento do conector com a conta (fluxo de "código no aparelho").

1. Conector: POST /pair/start  -> recebe device_code (segredo) e user_code (ABCD-1234)
2. Pessoa, logada no site: POST /pair/confirm com o user_code
3. Conector: POST /pair/poll a cada `interval` s -> recebe a chave do conector

A chave é gerada só na entrega (passo 3) e nunca fica guardada em texto puro.
"""

import uuid

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from icn_backend.auth import hash_secret, new_connector_key, new_device_code, new_user_code, normalize_user_code
from icn_backend.deps import NowDep, SettingsDep, StoreDep, UserDep
from icn_backend.models import Connector, PairConfirm, PairPoll, PairResult, PairStart
from icn_backend.store import Conflict, NotFound

router = APIRouter(prefix="/pair", tags=["pareamento do conector"])
POLL_INTERVAL_S = 3


@router.post("/start")
def start(store: StoreDep, settings: SettingsDep) -> PairStart:
    device_code, user_code = new_device_code(), new_user_code()
    store.create_pairing(hash_secret(device_code), user_code, settings.pairing_ttl_s)
    return PairStart(
        device_code=device_code,
        user_code=user_code,
        verification_url=f"{settings.frontend_url}/conectar/?codigo={user_code}",
        expires_in=settings.pairing_ttl_s,
        interval=POLL_INTERVAL_S,
    )


@router.post("/confirm", status_code=204)
def confirm(body: PairConfirm, user: UserDep, store: StoreDep) -> None:
    pairing = store.find_pairing(normalize_user_code(body.user_code))
    if pairing is None:
        raise NotFound("código não encontrado ou expirado; gere outro no conector")
    store.confirm_pairing(pairing["device_hash"], user.user_id, body.name)


@router.post("/poll", responses={428: {"description": "aguardando confirmação no site"}})
def poll(body: PairPoll, store: StoreDep, now: NowDep) -> PairResult:
    device_hash = hash_secret(body.device_code)
    pairing = store.get_pairing(device_hash)
    if pairing is None:
        raise NotFound("pareamento expirado; reinicie no conector")
    if pairing["status"] == "pending":
        return JSONResponse({"detail": "authorization_pending"}, status_code=428)  # type: ignore[return-value]
    if pairing["status"] != "confirmed":
        raise Conflict("este pareamento já foi concluído")
    connector = Connector(
        connector_id=uuid.uuid4().hex[:12],
        owner_id=pairing["owner_id"],
        name=pairing.get("connector_name", "Conector"),
        created_at=now,
    )
    key, key_hash = new_connector_key(connector.connector_id)
    store.deliver_pairing(device_hash, connector, key_hash)
    return PairResult(connector_id=connector.connector_id, connector_key=key, owner_id=connector.owner_id)
