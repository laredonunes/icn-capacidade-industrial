"""Chat de dúvidas da página inicial (público, sem login)."""

import time

from fastapi import APIRouter, HTTPException, Request

from icn_backend import faq
from icn_backend.deps import SettingsDep

router = APIRouter(prefix="/faq", tags=["dúvidas"])


@router.post("")
def ask(body: faq.FaqAsk, request: Request, settings: SettingsDep) -> faq.FaqAnswer:
    now = time.monotonic()
    ip = request.client.host if request.client else "?"
    if not request.app.state.faq_limiter.allow(ip, now) or not request.app.state.faq_total.allow("*", now):
        raise HTTPException(429, "muitas perguntas seguidas; tente daqui a pouco")
    answer = faq.ask_llm(body, settings, request.app.state.groq_client)
    if answer is None:
        raise HTTPException(503, "assistente indisponível agora")
    return faq.FaqAnswer(answer=answer)
