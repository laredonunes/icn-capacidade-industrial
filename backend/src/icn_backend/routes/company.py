"""Empresa da conta e integração com ERP (login Clerk)."""

import ipaddress
from datetime import datetime
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from icn_backend.deps import NowDep, StoreDep, UserDep, WebhooksDep
from icn_backend.erp import Delivery, new_erp_key, new_webhook_secret
from icn_backend.invoices import digits, valid_cnpj
from icn_backend.models import Company, CompanyUpdate, ErpKey

router = APIRouter(prefix="/company", tags=["empresa e ERP"])


class CompanyView(BaseModel):
    company: Company
    has_erp_key: bool


def _check_webhook_url(url: str) -> str:
    """Só HTTPS para um nome público: o backend não chama a própria rede."""
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host:
        raise HTTPException(422, "a URL do webhook precisa começar com https://")
    try:
        ipaddress.ip_address(host)
        raise HTTPException(422, "use um nome de domínio na URL do webhook, não um IP")
    except ValueError:
        pass
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise HTTPException(422, "a URL do webhook precisa ser pública")
    return url.strip()


def _view(store, user_id: str) -> CompanyView:
    return CompanyView(company=store.get_company(user_id), has_erp_key=store.get_erp_key_hash(user_id) is not None)


@router.get("")
def get_company(user: UserDep, store: StoreDep) -> CompanyView:
    return _view(store, user.user_id)


@router.put("")
def update_company(body: CompanyUpdate, user: UserDep, store: StoreDep) -> CompanyView:
    company = store.get_company(user.user_id)
    changes = body.model_dump(exclude_unset=True)
    if "cnpj" in changes:
        cnpj = digits(changes["cnpj"]) or None
        if cnpj and not valid_cnpj(cnpj):
            raise HTTPException(422, "CNPJ inválido (confira os dígitos verificadores)")
        changes["cnpj"] = cnpj
    if "webhook_url" in changes:
        changes["webhook_url"] = _check_webhook_url(changes["webhook_url"]) if changes["webhook_url"] else None
    if changes.get("legal_name") is not None:
        changes["legal_name"] = changes["legal_name"].strip() or None
    company = company.model_copy(update=changes)
    if company.requires_invoice and not company.cnpj:
        raise HTTPException(422, "cadastre o CNPJ antes de exigir nota fiscal")
    if company.webhook_url and not company.webhook_secret:
        company = company.model_copy(update={"webhook_secret": new_webhook_secret()})
    store.save_company(user.user_id, company)
    return _view(store, user.user_id)


@router.post("/erp-key")
def rotate_erp_key(user: UserDep, store: StoreDep, now: NowDep) -> ErpKey:
    """Gera (ou troca) a chave de API do ERP. A anterior deixa de valer."""
    key, key_hash = new_erp_key(user.user_id)
    company = store.get_company(user.user_id).model_copy(update={"erp_key_created_at": now})
    store.save_erp_key(user.user_id, company, key_hash)
    return ErpKey(erp_key=key, created_at=now)


@router.post("/webhook-secret")
def rotate_webhook_secret(user: UserDep, store: StoreDep) -> CompanyView:
    company = store.get_company(user.user_id)
    if not company.webhook_url:
        raise HTTPException(422, "cadastre a URL do webhook primeiro")
    store.save_company(user.user_id, company.model_copy(update={"webhook_secret": new_webhook_secret()}))
    return _view(store, user.user_id)


@router.post("/webhook-test")
def test_webhook(user: UserDep, store: StoreDep, webhooks: WebhooksDep, now: NowDep) -> Delivery:
    company = store.get_company(user.user_id)
    delivery = webhooks.send(
        company.webhook_url, company.webhook_secret, "ping", {"message": "teste do webhook", "at": datetime.isoformat(now)}, now
    )
    if delivery is None:
        raise HTTPException(422, "cadastre a URL do webhook primeiro")
    return delivery
