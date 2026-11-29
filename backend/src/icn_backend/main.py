"""API da plataforma ICN Capacidade Industrial.

- /pair/* ................ pareamento do conector com a conta
- /connectors, /printers . área do fornecedor (login Clerk)
- /marketplace/* ......... vitrine pública
- /reservations, /wallet . área do consumidor (login Clerk)
- /company ............... empresa e integração com ERP (login Clerk)
- /erp/* ................. ERP do cliente ou do fornecedor (chave icn_ek_)
- /copilot ............... copiloto de engenharia: pedido em texto → máquinas (login Clerk)
- /faq ................... chat de dúvidas da página inicial (público, limite por IP)
- /agent/* ............... conectores (chave icn_ck_)
- /public/*, /health ..... sem login
"""

from collections.abc import Callable
from datetime import datetime

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from mangum import Mangum

from icn_backend import __version__
from icn_backend.auth import AuthError, ClerkVerifier
from icn_backend.copilot import RateLimiter
from icn_backend.deps import Forbidden, utcnow
from icn_backend.erp import HttpNotifier, Notifier, Webhooks
from icn_backend.faq import PER_IP_PER_HOUR as FAQ_PER_IP
from icn_backend.faq import TOTAL_PER_HOUR as FAQ_TOTAL
from icn_backend.gcode import GcodeRejected
from icn_backend.invoices import InvoiceXmlError
from icn_backend.routes import (
    agent,
    company,
    copilot,
    erp,
    faq,
    marketplace,
    pairing,
    printer_models,
    provider,
    public,
    reservations,
    uploads,
    wallet,
)
from icn_backend.scheduling import ScheduleError
from icn_backend.settings import Settings
from icn_backend.store import Conflict, InsufficientCredits, NotFound, Store

ERRORS: dict[type[Exception], int] = {
    NotFound: 404,
    Conflict: 409,
    AuthError: 401,
    Forbidden: 403,
    InsufficientCredits: 402,
    ScheduleError: 422,
    GcodeRejected: 422,
    InvoiceXmlError: 422,
}


def create_app(
    settings: Settings,
    store: Store | None = None,
    verifier: ClerkVerifier | None = None,
    clock: Callable[[], datetime] = utcnow,
    notifier: Notifier | None = None,
    groq_client=None,
) -> FastAPI:
    app = FastAPI(title="ICN Capacidade Industrial", version=__version__)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type"],
    )
    app.state.settings = settings
    app.state.store = store or Store(settings)
    app.state.verifier = verifier or ClerkVerifier(settings.clerk_issuer, settings.clerk_authorized_parties)
    app.state.clock = clock
    app.state.webhooks = Webhooks(notifier or HttpNotifier(), settings.frontend_url)
    app.state.groq_client = groq_client  # None: o copiloto cria o cliente HTTP na hora
    app.state.copilot_limiter = RateLimiter()
    app.state.faq_limiter = RateLimiter(limit=FAQ_PER_IP)
    app.state.faq_total = RateLimiter(limit=FAQ_TOTAL)

    for exc_type, status in ERRORS.items():

        async def handler(_: Request, exc: Exception, status: int = status) -> JSONResponse:
            headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
            return JSONResponse({"detail": str(exc)}, status_code=status, headers=headers)

        app.add_exception_handler(exc_type, handler)

    for module in (public, pairing, provider, marketplace, printer_models, uploads, reservations, wallet, agent, company, erp, copilot, faq):
        app.include_router(module.router)
    return app


_handler = None


def lambda_handler(event, context):
    """Ponto de entrada da Lambda (API Gateway HTTP API, payload 2.0)."""
    global _handler
    if _handler is None:
        _handler = Mangum(create_app(Settings.from_env()), lifespan="off")
    return _handler(event, context)
