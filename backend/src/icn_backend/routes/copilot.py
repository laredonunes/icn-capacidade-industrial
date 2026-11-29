"""Copiloto de engenharia (login Clerk): pedido em texto → máquinas que servem."""

import time

from fastapi import APIRouter, HTTPException, Request

from icn_backend import copilot
from icn_backend.deps import NowDep, SettingsDep, StoreDep, UserDep
from icn_backend.routes.marketplace import _issues_invoice, _public
from icn_backend.scheduling import TZ

router = APIRouter(prefix="/copilot", tags=["copiloto"])


@router.post("")
def ask(body: copilot.CopilotAsk, request: Request, user: UserDep, store: StoreDep, settings: SettingsDep, now: NowDep) -> copilot.CopilotAnswer:
    if not request.app.state.copilot_limiter.allow(user.user_id, time.monotonic()):
        raise HTTPException(429, f"limite de {copilot.RATE_LIMIT} perguntas por hora; tente mais tarde")
    today = now.astimezone(TZ).date()
    cities = sorted({p.region.city for p in store.published_printers() if p.region})
    rules = copilot.parse_rules(body.text, cities, today)
    llm = copilot.parse_llm(body.text, settings, today, request.app.state.groq_client)
    need = copilot.merge(llm, rules)
    issuers: dict[str, bool] = {}

    def public(p):
        return _public(p, now, settings.online_after_s, _issues_invoice(store, p.owner_id, issuers))

    matches, excluded = copilot.search(store, need, now, settings, public)
    return copilot.CopilotAnswer(
        need=need,
        understood_by="ia" if llm is not None else "regras",
        message=copilot.message(need, matches, excluded),
        matches=matches,
        excluded=excluded,
    )
