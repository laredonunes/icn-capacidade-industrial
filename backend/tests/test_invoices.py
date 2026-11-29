"""Cliente com ERP: o pagamento ao fornecedor só sai com a NFS-e conferida."""

import json
from datetime import UTC, datetime

import pytest
from conftest import ISSUER, PRIVATE_KEY, SETTINGS, agent, user
from fastapi.testclient import TestClient
from helpers import (
    CONSUMER,
    PROVIDER,
    book,
    buy,
    provider_with_printer,
    receipt_for,
    upload_and_submit,
    wallet,
)

from icn_backend import invoices
from icn_backend.auth import ClerkVerifier
from icn_backend.erp import sign
from icn_backend.main import create_app
from icn_backend.models import InvoiceRequest, Reservation, ReservationState

START, END = "2026-11-16T17:00:00Z", "2026-11-16T19:00:00Z"  # 14h–16h em SP


def make_cnpj(base: str) -> str:
    for dv1 in "0123456789":
        for dv2 in "0123456789":
            if invoices.valid_cnpj(base + dv1 + dv2):
                return base + dv1 + dv2
    raise AssertionError


PROVIDER_CNPJ = make_cnpj("112223330001")
CONSUMER_CNPJ = make_cnpj("445556660001")


class Recorder:
    def __init__(self) -> None:
        self.calls: list[tuple[str, bytes, dict]] = []
        self.status = 200

    def post(self, url: str, body: bytes, headers: dict[str, str]) -> int:
        self.calls.append((url, body, headers))
        return self.status

    def events(self, url: str | None = None) -> list[str]:
        return [json.loads(b)["event"] for u, b, _ in self.calls if url is None or u == url]


@pytest.fixture
def hooks() -> Recorder:
    return Recorder()


@pytest.fixture
def client(store, clock, hooks) -> TestClient:
    verifier = ClerkVerifier(ISSUER, SETTINGS.clerk_authorized_parties, key_resolver=lambda _t: PRIVATE_KEY.public_key())
    return TestClient(create_app(SETTINGS, store=store, verifier=verifier, clock=clock, notifier=hooks))


def setup_companies(client, requires_invoice: bool = True) -> None:
    r = client.put(
        "/company",
        json={"cnpj": PROVIDER_CNPJ, "legal_name": "Lab 3D Ltda", "webhook_url": "https://erp.fornecedor.com.br/icn"},
        headers=user(PROVIDER),
    )
    assert r.status_code == 200, r.text
    r = client.put(
        "/company",
        json={
            "cnpj": f"{CONSUMER_CNPJ[:2]}.{CONSUMER_CNPJ[2:5]}.{CONSUMER_CNPJ[5:8]}/{CONSUMER_CNPJ[8:12]}-{CONSUMER_CNPJ[12:]}",
            "legal_name": "Cliente Indústria SA",
            "requires_invoice": requires_invoice,
            "webhook_url": "https://erp.cliente.com.br/webhooks/icn",
        },
        headers=user(CONSUMER),
    )
    assert r.status_code == 200, r.text
    assert r.json()["company"]["cnpj"] == CONSUMER_CNPJ


def printed(client, aws, clock) -> tuple[str, str, dict]:
    """Reserva de 2 h (20 créditos) impressa até o recibo válido."""
    key, printer = provider_with_printer(client)
    buy(client, 100)
    rid = book(client, printer["printer_id"], START, END).json()["reservation"]["reservation_id"]
    upload_and_submit(client, aws, rid)
    clock.advance(hours=4)
    job = client.get("/agent/jobs/next", headers=agent(key)).json()
    client.post(f"/agent/jobs/{rid}/started", headers=agent(key))
    check = client.post(
        f"/agent/jobs/{rid}/receipt", json=receipt_for(rid, printer["printer_id"], job["file_sha256"]), headers=agent(key)
    )
    assert check.json()["valid"] is True
    return rid, key, printer


def test_cnpj_validation():
    assert invoices.valid_cnpj("11222333000181")
    assert not invoices.valid_cnpj("11222333000182")
    assert not invoices.valid_cnpj("11111111111111")
    assert invoices.fmt_cnpj("11222333000181") == "11.222.333/0001-81"


def test_company_rules(client):
    bad = client.put("/company", json={"cnpj": "11.222.333/0001-82"}, headers=user(CONSUMER))
    assert bad.status_code == 422 and "CNPJ" in bad.json()["detail"]
    assert client.put("/company", json={"requires_invoice": True}, headers=user(CONSUMER)).status_code == 422
    for url in ("http://erp.com/x", "https://127.0.0.1/x", "https://localhost/x", "https://erp.internal/x"):
        assert client.put("/company", json={"webhook_url": url}, headers=user(CONSUMER)).status_code == 422, url
    ok = client.put("/company", json={"webhook_url": "https://erp.com/x"}, headers=user(CONSUMER)).json()
    assert ok["company"]["webhook_secret"].startswith("whsec_")


def test_marketplace_shows_who_issues_invoice(client):
    _, printer = provider_with_printer(client)
    pid = printer["printer_id"]
    assert client.get(f"/marketplace/printers/{pid}").json()["issues_invoice"] is False
    client.put("/company", json={"cnpj": PROVIDER_CNPJ}, headers=user(PROVIDER))
    assert client.get(f"/marketplace/printers/{pid}").json()["issues_invoice"] is True
    assert [p["issues_invoice"] for p in client.get("/marketplace/printers").json()] == [True]


def test_without_erp_pays_on_receipt_as_before(client, aws, clock, hooks):
    setup_companies(client, requires_invoice=False)
    rid, _, _ = printed(client, aws, clock)
    assert client.get(f"/reservations/{rid}", headers=user(CONSUMER)).json()["state"] == "completed"
    assert wallet(client, PROVIDER)["balance"] == 20
    assert hooks.calls == []


def test_invoice_flow_holds_credits_until_valid_nfse(client, aws, clock, hooks):
    setup_companies(client)
    rid, _, _ = printed(client, aws, clock)

    r = client.get(f"/reservations/{rid}", headers=user(CONSUMER)).json()
    assert r["state"] == "awaiting_invoice" and r["requires_invoice"] is True
    request = r["invoice_request"]
    assert request["provider_cnpj"] == PROVIDER_CNPJ and request["taker_cnpj"] == CONSUMER_CNPJ
    assert request["amount_brl"] == "20.00" and request["reference"] in request["description"]
    assert wallet(client, CONSUMER) == {"user_id": CONSUMER, "balance": 80, "held": 20}
    assert wallet(client, PROVIDER)["balance"] == 0
    assert client.post(f"/reservations/{rid}/cancel", headers=user(CONSUMER)).status_code == 409

    # os dois ERPs recebem o pedido, assinado
    assert hooks.events() == ["invoice.requested", "invoice.requested"]
    url, body, headers = hooks.calls[1]
    secret = client.get("/company", headers=user(CONSUMER)).json()["company"]["webhook_secret"]
    assert url == "https://erp.cliente.com.br/webhooks/icn"
    assert headers["X-ICN-Signature"] == sign(secret, headers["X-ICN-Timestamp"], body)
    assert json.loads(body)["data"]["role"] == "consumer"

    # só o fornecedor envia a nota
    sample = client.get(f"/reservations/{rid}/invoice-sample", headers=user(PROVIDER))
    assert sample.status_code == 200 and "<infNFSe" in sample.text
    assert client.post(f"/reservations/{rid}/invoice", json={"xml": sample.text}, headers=user(CONSUMER)).status_code == 404

    # nota com valor errado: recusada, créditos continuam bloqueados
    wrong = sample.text.replace("<vServ>20.00</vServ>", "<vServ>25.00</vServ>")
    check = client.post(f"/reservations/{rid}/invoice", json={"xml": wrong}, headers=user(PROVIDER)).json()
    assert check["accepted"] is False and "valor da nota (R$ 25,00) diferente do valor da reserva (R$ 20,00)" in check["problems"]
    assert check["reservation"]["state"] == "awaiting_invoice"
    assert wallet(client, PROVIDER)["balance"] == 0

    # nota certa: aprovada e pagamento liberado
    check = client.post(f"/reservations/{rid}/invoice", json={"xml": sample.text}, headers=user(PROVIDER)).json()
    assert check["accepted"] is True, check["problems"]
    invoice = check["reservation"]["invoice"]
    assert len(invoice["access_key"]) == 50 and invoice["environment"] == "homologação"
    assert invoice["signature_checked"] is False and invoice["source"] == "site"
    assert client.get(f"/reservations/{rid}", headers=user(CONSUMER)).json()["state"] == "completed"
    assert wallet(client, CONSUMER) == {"user_id": CONSUMER, "balance": 80, "held": 0}
    assert wallet(client, PROVIDER)["balance"] == 20
    assert hooks.events("https://erp.cliente.com.br/webhooks/icn") == [
        "invoice.requested",
        "invoice.rejected",
        "invoice.approved",
    ]
    # nota já aceita: não recebe outra
    assert client.post(f"/reservations/{rid}/invoice", json={"xml": sample.text}, headers=user(PROVIDER)).status_code == 409


def test_erp_api_with_key(client, aws, clock):
    setup_companies(client)
    rid, _, _ = printed(client, aws, clock)
    assert client.get("/erp/reservations", headers=agent("icn_ek_00_x")).status_code == 401

    provider_key = client.post("/company/erp-key", headers=user(PROVIDER)).json()["erp_key"]
    consumer_key = client.post("/company/erp-key", headers=user(CONSUMER)).json()["erp_key"]
    assert client.get("/company", headers=user(PROVIDER)).json()["has_erp_key"] is True

    pending = client.get("/erp/reservations?state=awaiting_invoice", headers=agent(provider_key)).json()
    assert [(p["reservation_id"], p["role"]) for p in pending] == [(rid, "provider")]
    sample = client.get(f"/reservations/{rid}/invoice-sample", headers=user(PROVIDER)).text

    assert client.post(f"/erp/reservations/{rid}/invoice", json={"xml": sample}, headers=agent(consumer_key)).status_code == 404
    check = client.post(f"/erp/reservations/{rid}/invoice", json={"xml": sample}, headers=agent(provider_key)).json()
    assert check["accepted"] is True and check["reservation"]["invoice"]["source"] == "erp"

    seen = client.get(f"/erp/reservations/{rid}", headers=agent(consumer_key)).json()
    assert seen["role"] == "consumer" and seen["state"] == "completed" and seen["invoice"]["accepted"] is True
    assert seen["receipt_url"].endswith(f"/recibos/ver/?id={rid}")

    # trocar a chave invalida a anterior
    client.post("/company/erp-key", headers=user(PROVIDER))
    assert client.get("/erp/reservations", headers=agent(provider_key)).status_code == 401


def test_rejects_unsafe_or_foreign_xml(client, aws, clock):
    setup_companies(client)
    rid, _, _ = printed(client, aws, clock)
    bomb = '<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x "y">]><a>&x;</a>'
    r = client.post(f"/reservations/{rid}/invoice", json={"xml": bomb}, headers=user(PROVIDER))
    assert r.status_code == 422 and "DOCTYPE" in r.json()["detail"]
    r = client.post(f"/reservations/{rid}/invoice", json={"xml": "<nota><numero>1</numero></nota>"}, headers=user(PROVIDER))
    assert r.status_code == 422 and "infNFSe" in r.json()["detail"]


def test_webhook_failure_does_not_block(client, aws, clock, hooks):
    hooks.status = 500
    setup_companies(client)
    rid, _, _ = printed(client, aws, clock)
    assert client.get(f"/reservations/{rid}", headers=user(CONSUMER)).json()["state"] == "awaiting_invoice"
    ping = client.post("/company/webhook-test", headers=user(CONSUMER)).json()
    assert ping == {
        "event": "ping",
        "url": "https://erp.cliente.com.br/webhooks/icn",
        "delivered": False,
        "status_code": 500,
        "error": None,
    }


def test_parse_reads_national_layout():
    now = datetime(2026, 11, 16, tzinfo=UTC)
    req = InvoiceRequest(
        provider_cnpj=PROVIDER_CNPJ,
        taker_cnpj=CONSUMER_CNPJ,
        taker_name="Cliente & Filhos <SA>",
        amount_brl="12.50",
        reference="ICN-ABCDEF12",
        description="Impressão 3D, arquivo a&b.gcode. Reserva ICN-ABCDEF12.",
        requested_at=now,
    )
    r = Reservation(
        reservation_id="abcdef12" + "0" * 24,
        printer_id="p",
        connector_id="c",
        provider_id="a",
        consumer_id="b",
        start=now,
        end=now,
        cost=12,
        state=ReservationState.AWAITING_INVOICE,
        file_name="a&b.gcode",
        created_at=now,
        updated_at=now,
    )
    inv = invoices.parse(invoices.sample_xml(r, req, now), now, "site")
    assert inv.provider_cnpj == PROVIDER_CNPJ and inv.taker_cnpj == CONSUMER_CNPJ
    assert inv.amount_brl == "12.50" and "a&b.gcode" in (inv.description or "")
    assert invoices.check(inv, req) == []


def test_provider_booking_own_machine_gets_paid(client, aws, clock):
    """Mesma conta como fornecedora e cliente: pagar não pode mexer duas vezes na mesma carteira."""
    key, printer = provider_with_printer(client)
    buy(client, 100, who=PROVIDER)
    rid = book(client, printer["printer_id"], START, END, who=PROVIDER).json()["reservation"]["reservation_id"]
    key_s3 = f"reservations/{rid}/peca.gcode"
    aws.client("s3").put_object(Bucket=SETTINGS.gcode_bucket, Key=key_s3, Body=b"G28\nG1 X10 Y10\nG1 X20 Y20\n")
    assert client.post(f"/reservations/{rid}/submit", headers=user(PROVIDER)).status_code == 200
    clock.advance(hours=4)
    job = client.get("/agent/jobs/next", headers=agent(key)).json()
    client.post(f"/agent/jobs/{rid}/started", headers=agent(key))
    check = client.post(
        f"/agent/jobs/{rid}/receipt", json=receipt_for(rid, printer["printer_id"], job["file_sha256"]), headers=agent(key)
    )
    assert check.status_code == 200, check.text
    assert wallet(client, PROVIDER) == {"user_id": PROVIDER, "balance": 100, "held": 0}
