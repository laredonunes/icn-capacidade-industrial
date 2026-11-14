"""Autenticação.

- Pessoas: token de sessão do Clerk (JWT RS256), validado com o JWKS público da
  instância. O backend não guarda senhas nem usa a secret key do Clerk.
- Conectores: chave própria `icn_ck_<connector_id>_<segredo>`, entregue uma única
  vez ao conector no pareamento (código mostrado no conector e confirmado no
  site). O backend guarda só o SHA-256 do segredo.
"""

import hashlib
import hmac
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import jwt

KEY_PREFIX = "icn_ck_"
USER_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # sem 0/O, 1/I


class AuthError(Exception):
    pass


@dataclass(frozen=True)
class User:
    user_id: str
    session_id: str | None = None


KeyResolver = Callable[[str], Any]  # recebe o token, devolve a chave pública


class ClerkVerifier:
    def __init__(
        self,
        issuer: str,
        authorized_parties: tuple[str, ...] = (),
        key_resolver: KeyResolver | None = None,
        leeway_s: int = 10,
    ) -> None:
        if not issuer:
            raise ValueError("CLERK_ISSUER (ou CLERK_PUBLISHABLE_KEY) não configurado")
        self.issuer = issuer.rstrip("/")
        self.authorized_parties = authorized_parties
        self.leeway_s = leeway_s
        if key_resolver is None:
            client = jwt.PyJWKClient(f"{self.issuer}/.well-known/jwks.json", cache_keys=True, lifespan=3600)
            key_resolver = lambda token: client.get_signing_key_from_jwt(token).key  # noqa: E731
        self._resolve_key = key_resolver

    def verify(self, token: str) -> User:
        try:
            claims = jwt.decode(
                token,
                self._resolve_key(token),
                algorithms=["RS256"],
                issuer=self.issuer,
                leeway=self.leeway_s,
                options={"require": ["exp", "iat", "sub", "iss"]},
            )
        except (jwt.PyJWTError, ValueError) as exc:
            raise AuthError(f"token inválido: {exc}") from exc
        azp = claims.get("azp")
        if self.authorized_parties and azp not in self.authorized_parties:
            raise AuthError(f"origem não autorizada: {azp!r}")
        return User(user_id=claims["sub"], session_id=claims.get("sid"))


# ---- conectores --------------------------------------------------------------


def new_connector_key(connector_id: str) -> tuple[str, str]:
    """Devolve (chave completa para o conector, hash para guardar)."""
    secret = secrets.token_urlsafe(32)
    return f"{KEY_PREFIX}{connector_id}_{secret}", hash_secret(secret)


def new_device_code() -> str:
    return secrets.token_urlsafe(32)


def new_user_code() -> str:
    raw = "".join(secrets.choice(USER_CODE_ALPHABET) for _ in range(8))
    return f"{raw[:4]}-{raw[4:]}"


def normalize_user_code(code: str) -> str:
    raw = "".join(ch for ch in code.upper() if ch.isalnum())
    return f"{raw[:4]}-{raw[4:]}"


def hash_secret(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def parse_connector_key(key: str) -> tuple[str, str]:
    """Separa (connector_id, segredo). connector_id não contém '_'."""
    if not key.startswith(KEY_PREFIX):
        raise AuthError("chave de conector inválida")
    connector_id, sep, secret = key[len(KEY_PREFIX) :].partition("_")
    if not sep or not connector_id or not secret:
        raise AuthError("chave de conector inválida")
    return connector_id, secret


def secret_matches(secret: str, stored_hash: str) -> bool:
    return hmac.compare_digest(hash_secret(secret), stored_hash)
