"""Configuração por variáveis de ambiente (definidas pelo Terraform na Lambda)."""

import base64
import os
from dataclasses import dataclass, field


def issuer_from_publishable_key(key: str) -> str:
    """A publishable key do Clerk é 'pk_<env>_' + base64('<frontend-api>$')."""
    encoded = key.split("_", 2)[-1]
    encoded += "=" * (-len(encoded) % 4)
    host = base64.b64decode(encoded).decode().rstrip("$")
    return f"https://{host}"


@dataclass(frozen=True)
class Settings:
    table_prefix: str = "icn-demo"
    gcode_bucket: str = "icn-gcode"
    clerk_issuer: str = ""
    clerk_authorized_parties: tuple[str, ...] = ()
    cors_origins: tuple[str, ...] = field(default_factory=lambda: ("http://localhost:3000",))
    frontend_url: str = "http://localhost:3000"
    payments_mode: str = "simulated"  # simulated | abacatepay (futuro)
    max_gcode_bytes: int = 50 * 1024 * 1024
    upload_url_ttl_s: int = 900
    download_url_ttl_s: int = 3600
    pairing_ttl_s: int = 600
    online_after_s: int = 90  # impressora "online" se mandou heartbeat há menos que isso
    dispatch_early_s: int = 120  # conector pode baixar o job até 2 min antes do início
    aws_endpoint_url: str = ""  # só no desenvolvimento local (moto); vazio = AWS de verdade
    groq_api_key: str = ""  # copiloto: sem chave, entende o pedido só pelas regras
    groq_model: str = "openai/gpt-oss-120b"

    def table(self, name: str) -> str:
        return f"{self.table_prefix}-{name}"

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ.get
        issuer = env("CLERK_ISSUER", "")
        if not issuer and env("CLERK_PUBLISHABLE_KEY"):
            issuer = issuer_from_publishable_key(env("CLERK_PUBLISHABLE_KEY", ""))

        def csv(name: str, default: str = "") -> tuple[str, ...]:
            return tuple(x.strip() for x in env(name, default).split(",") if x.strip())

        origins = csv("CORS_ORIGINS", "http://localhost:3000")
        return cls(
            table_prefix=env("TABLE_PREFIX", cls.table_prefix),
            gcode_bucket=env("GCODE_BUCKET", cls.gcode_bucket),
            clerk_issuer=issuer.rstrip("/"),
            clerk_authorized_parties=csv("CLERK_AUTHORIZED_PARTIES"),
            cors_origins=origins,
            frontend_url=env("FRONTEND_URL", origins[0] if origins else cls.frontend_url).rstrip("/"),
            payments_mode=env("PAYMENTS_MODE", cls.payments_mode),
            aws_endpoint_url=env("ICN_AWS_ENDPOINT_URL", ""),
            groq_api_key=env("GROQ_API_KEY", ""),
            groq_model=env("GROQ_MODEL", "") or cls.groq_model,
        )
