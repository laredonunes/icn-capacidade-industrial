"""Dependências comuns das rotas: autenticação, acesso ao banco e relógio."""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, Header, Request

from icn_backend.auth import AuthError, User, parse_connector_key, secret_matches
from icn_backend.erp import Webhooks, parse_erp_key
from icn_backend.models import Connector, Printer
from icn_backend.settings import Settings
from icn_backend.store import NotFound, Store


class Forbidden(Exception):
    pass


def get_store(request: Request) -> Store:
    return request.app.state.store


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_clock(request: Request) -> Callable[[], datetime]:
    return request.app.state.clock


def bearer(authorization: str = Header(default="")) -> str:
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise AuthError("envie 'Authorization: Bearer <token>'")
    return token.strip()


def current_user(request: Request, token: Annotated[str, Depends(bearer)]) -> User:
    return request.app.state.verifier.verify(token)


def current_connector(token: Annotated[str, Depends(bearer)], store: Annotated[Store, Depends(get_store)]) -> Connector:
    connector_id, secret = parse_connector_key(token)
    stored = store.get_connector_key_hash(connector_id)
    if stored is None or not secret_matches(secret, stored):
        raise AuthError("chave de conector inválida")
    return store.get_connector(connector_id)


def get_webhooks(request: Request) -> Webhooks:
    return request.app.state.webhooks


def current_erp(token: Annotated[str, Depends(bearer)], store: Annotated[Store, Depends(get_store)]) -> User:
    """Conta dona da chave do ERP (icn_ek_...)."""
    user_id, secret = parse_erp_key(token)
    stored = store.get_erp_key_hash(user_id)
    if stored is None or not secret_matches(secret, stored):
        raise AuthError("chave de ERP inválida")
    return User(user_id=user_id)


StoreDep = Annotated[Store, Depends(get_store)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
UserDep = Annotated[User, Depends(current_user)]
ConnectorDep = Annotated[Connector, Depends(current_connector)]
WebhooksDep = Annotated[Webhooks, Depends(get_webhooks)]
ErpUserDep = Annotated[User, Depends(current_erp)]


def now(clock: Annotated[Callable[[], datetime], Depends(get_clock)]) -> datetime:
    return clock()


NowDep = Annotated[datetime, Depends(now)]


def utcnow() -> datetime:
    return datetime.now(UTC)


def own_connector(store: Store, connector_id: str, user: User) -> Connector:
    connector = store.get_connector(connector_id)
    if connector.owner_id != user.user_id:
        raise NotFound(f"conector {connector_id} não encontrado")
    return connector


def own_printer(store: Store, printer_id: str, user: User) -> tuple[Printer, int]:
    printer, version = store.get_printer(printer_id)
    if printer.owner_id != user.user_id:
        raise NotFound(f"impressora {printer_id} não encontrada")
    return printer, version
