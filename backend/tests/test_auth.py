import base64

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from icn_backend.auth import AuthError, new_connector_key, normalize_user_code, parse_connector_key, secret_matches
from icn_backend.settings import issuer_from_publishable_key

from conftest import agent, make_token, user
from helpers import pair_connector


def test_health_is_public(client):
    assert client.get("/health").json()["ok"] is True


def test_valid_clerk_token(client):
    assert client.get("/me", headers=user("user_abc")).json() == {"user_id": "user_abc"}


@pytest.mark.parametrize(
    "token",
    [
        make_token("u", ttl=-120),
        make_token("u", issuer="https://outra.clerk.accounts.dev"),
        make_token("u", azp="https://site-malicioso.com"),
        make_token("u", key=rsa.generate_private_key(public_exponent=65537, key_size=2048)),
        "nao-e-um-jwt",
    ],
    ids=["expirado", "issuer", "azp", "assinatura", "lixo"],
)
def test_rejected_tokens(client, token):
    assert client.get("/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_protected_routes_need_login(client):
    for method, path in [("get", "/connectors"), ("get", "/wallet"), ("get", "/reservations"), ("post", "/pair/confirm")]:
        assert getattr(client, method)(path).status_code == 401, path


def test_connector_key_roundtrip():
    key, stored = new_connector_key("abc123")
    connector_id, secret = parse_connector_key(key)
    assert connector_id == "abc123"
    assert secret_matches(secret, stored)
    assert not secret_matches(secret + "x", stored)
    with pytest.raises(AuthError):
        parse_connector_key("icn_ck_semsegredo")


def test_wrong_connector_key_rejected(client):
    real = pair_connector(client)
    forged = real[: real.rindex("_") + 1] + "x" * 43
    assert client.get("/agent/me", headers=agent(real)).status_code == 200
    assert client.get("/agent/me", headers=agent(forged)).status_code == 401
    assert client.get("/agent/me", headers=agent("icn_ck_naoexiste_abc")).status_code == 401
    assert client.get("/agent/me", headers=user("alguem")).status_code == 401  # token de pessoa não serve


def test_user_code_normalization():
    assert normalize_user_code("abcd 2345") == "ABCD-2345"
    assert normalize_user_code("ABCD-2345") == "ABCD-2345"


def test_issuer_from_publishable_key():
    key = "pk_test_" + base64.b64encode(b"striking-jaguar-3547.clerk.accounts.dev$").decode().rstrip("=")
    assert issuer_from_publishable_key(key) == "https://striking-jaguar-3547.clerk.accounts.dev"
