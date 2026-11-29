"""Chat de dúvidas da página inicial: público, limitado e só com a Groq."""

import json

import httpx
import pytest
from conftest import ISSUER, PRIVATE_KEY, SETTINGS
from fastapi.testclient import TestClient

from icn_backend import faq
from icn_backend.auth import ClerkVerifier
from icn_backend.main import create_app
from icn_backend.settings import Settings


def make_client(store, clock, handler=None, key="chave-teste"):
    settings = Settings(**{**SETTINGS.__dict__, "groq_api_key": key})
    verifier = ClerkVerifier(ISSUER, SETTINGS.clerk_authorized_parties, key_resolver=lambda _t: PRIVATE_KEY.public_key())
    groq = httpx.Client(transport=httpx.MockTransport(handler)) if handler else None
    return TestClient(create_app(settings, store=store, verifier=verifier, clock=clock, groq_client=groq))


def answer_with(text, seen=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})

    return handler


def test_public_answer_uses_facts_and_history(store, clock):
    seen: list[dict] = []
    client = make_client(store, clock, answer_with("  Os créditos ficam bloqueados na reserva.  ", seen))
    r = client.post(
        "/faq",
        json={"question": "e se falhar?", "history": [{"author": "user", "text": "como pago?"}, {"author": "bot", "text": "Com créditos."}]},
    )
    assert r.status_code == 200, r.text
    assert r.json() == {"answer": "Os créditos ficam bloqueados na reserva."}
    messages = seen[0]["messages"]
    assert messages[0]["role"] == "system" and "créditos de hora-máquina" in messages[0]["content"]
    assert [m["role"] for m in messages[1:]] == ["user", "assistant", "user"]
    assert messages[-1]["content"] == "e se falhar?"


def test_without_key_or_on_error_is_503(store, clock):
    assert make_client(store, clock, key="").post("/faq", json={"question": "oi?"}).status_code == 503
    broken = make_client(store, clock, lambda _r: httpx.Response(500))
    assert broken.post("/faq", json={"question": "oi?"}).status_code == 503


def test_limits(store, clock):
    client = make_client(store, clock, answer_with("ok"))
    assert client.post("/faq", json={"question": "x" * 301}).status_code == 422
    for _ in range(faq.PER_IP_PER_HOUR):
        assert client.post("/faq", json={"question": "oi?"}).status_code == 200
    assert client.post("/faq", json={"question": "oi?"}).status_code == 429


@pytest.mark.parametrize("fact", ["SIMULADA", "não são investimento", "Klipper", "NFS-e", ".tap"])
def test_facts_cover_the_basics(fact):
    assert fact in faq.FACTS
