import time
from datetime import UTC, datetime, timedelta

import boto3
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from moto import mock_aws

from icn_backend.auth import ClerkVerifier
from icn_backend.main import create_app
from icn_backend.settings import Settings
from icn_backend.store import Store, create_resources

ISSUER = "https://teste-123.clerk.accounts.dev"
SETTINGS = Settings(
    table_prefix="t",
    gcode_bucket="t-gcode",
    clerk_issuer=ISSUER,
    clerk_authorized_parties=("http://localhost:3000",),
)
PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)

# segunda-feira, 16/11/2026, 10:00 em São Paulo (13:00 UTC)
MONDAY_10H = datetime(2026, 11, 16, 13, 0, tzinfo=UTC)


def make_token(sub: str, *, issuer: str = ISSUER, azp: str = "http://localhost:3000", ttl: int = 60, key=None) -> str:
    now = int(time.time())
    claims = {"sub": sub, "iss": issuer, "azp": azp, "iat": now, "nbf": now, "exp": now + ttl, "sid": "sess_1"}
    return jwt.encode(claims, key or PRIVATE_KEY, algorithm="RS256", headers={"kid": "test"})


def user(sub: str) -> dict:
    return {"Authorization": f"Bearer {make_token(sub)}"}


def agent(key: str) -> dict:
    return {"Authorization": f"Bearer {key}"}


class Clock:
    def __init__(self, start: datetime) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs) -> None:
        self.now += timedelta(**kwargs)


@pytest.fixture
def aws(monkeypatch):
    for var in ("AWS_PROFILE", "AWS_SESSION_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "sa-east-1")
    with mock_aws():
        session = boto3.session.Session(region_name="sa-east-1")
        create_resources(SETTINGS, session)
        yield session


@pytest.fixture
def store(aws) -> Store:
    return Store(SETTINGS, aws)


@pytest.fixture
def clock() -> Clock:
    return Clock(MONDAY_10H)


@pytest.fixture
def client(store, clock) -> TestClient:
    verifier = ClerkVerifier(ISSUER, SETTINGS.clerk_authorized_parties, key_resolver=lambda _t: PRIVATE_KEY.public_key())
    return TestClient(create_app(SETTINGS, store=store, verifier=verifier, clock=clock))
