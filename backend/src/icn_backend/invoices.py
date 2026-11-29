"""Aprovação pela nota fiscal de serviço (NFS-e), para clientes com ERP.

Fluxo, quando o cliente marcou "liberar o pagamento só com a NFS-e":

1. O recibo de produção é válido: a reserva vai para AWAITING_INVOICE e os
   créditos continuam bloqueados. A plataforma monta o pedido de nota
   (InvoiceRequest): CNPJ do prestador e do tomador, valor e o código da
   reserva, que precisa aparecer na descrição do serviço.
2. O fornecedor emite a NFS-e no sistema dele e envia o XML (pelo site ou pela
   API do ERP).
3. A plataforma confere o XML contra o pedido. Se bater, paga o fornecedor
   (COMPLETED). Se não, a reserva continua esperando uma nota correta.

O XML segue o leiaute da NFS-e Nacional (elementos infNFSe, DPS/infDPS, prest,
toma, serv, valores). A leitura ignora namespaces e procura os elementos pelo
nome, o que também aceita variações pequenas de versão.

Demonstração: a assinatura digital do XML não é conferida e notas de
homologação (tpAmb=2) são aceitas. Em produção, a conferência deve consultar a
nota pela chave de acesso no Ambiente de Dados Nacional (ADN) e validar a
assinatura.
"""

import hashlib
import re
import secrets
import xml.etree.ElementTree as ET
from datetime import datetime
from decimal import Decimal, InvalidOperation
from xml.sax.saxutils import escape

from icn_backend.models import Company, Invoice, InvoiceRequest, Reservation

CREDIT_BRL = Decimal("1.00")  # demonstração: 1 crédito = R$ 1,00
ENVIRONMENTS = {"1": "produção", "2": "homologação"}


# ---- CNPJ --------------------------------------------------------------------


def digits(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")


def valid_cnpj(cnpj: str) -> bool:
    """Confere os dois dígitos verificadores (só CNPJ numérico)."""
    if len(cnpj) != 14 or not cnpj.isdigit() or cnpj == cnpj[0] * 14:
        return False

    def dv(base: str) -> str:
        weights = list(range(len(base) - 7, 1, -1)) + list(range(9, 1, -1))
        rest = sum(int(d) * w for d, w in zip(base, weights, strict=True)) % 11
        return "0" if rest < 2 else str(11 - rest)

    return dv(cnpj[:12]) == cnpj[12] and dv(cnpj[:13]) == cnpj[13]


def fmt_cnpj(cnpj: str | None) -> str:
    d = digits(cnpj)
    if len(d) != 14:
        return cnpj or "—"
    return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"


# ---- pedido de nota ----------------------------------------------------------


def reference(r: Reservation) -> str:
    """Código curto que o fornecedor põe na descrição do serviço."""
    return f"ICN-{r.reservation_id[:8].upper()}"


def amount_brl(r: Reservation) -> str:
    return f"{(r.cost * CREDIT_BRL).quantize(Decimal('0.01'))}"


def build_request(r: Reservation, provider: Company, consumer: Company, now: datetime) -> InvoiceRequest:
    ref = reference(r)
    hours = (r.end - r.start).total_seconds() / 3600
    return InvoiceRequest(
        provider_cnpj=provider.cnpj,
        taker_cnpj=consumer.cnpj,
        taker_name=consumer.legal_name,
        amount_brl=amount_brl(r),
        reference=ref,
        description=(
            f"Impressão 3D sob encomenda ({hours:g} h-máquina, arquivo {r.file_name}). "
            f"Reserva {ref}. Recibo de produção: SHA-256 {(r.receipt.receipt_sha256 if r.receipt else '')[:16]}…"
        ),
        requested_at=now,
    )


# ---- leitura do XML ----------------------------------------------------------


class InvoiceXmlError(ValueError):
    pass


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _find(root: ET.Element, *path: str) -> ET.Element | None:
    """Primeiro elemento com esse caminho de nomes locais, em qualquer profundidade."""
    for el in root.iter():
        if _local(el.tag) != path[0]:
            continue
        node: ET.Element | None = el
        for name in path[1:]:
            node = next((c for c in node.iter() if c is not node and _local(c.tag) == name), None)
            if node is None:
                break
        if node is not None:
            return node
    return None


def _text(root: ET.Element, *path: str) -> str | None:
    el = _find(root, *path)
    return el.text.strip() if el is not None and el.text and el.text.strip() else None


def _party_cnpj(root: ET.Element, party: str) -> str | None:
    el = _find(root, party)
    if el is None:
        return None
    cnpj = next((c for c in el if _local(c.tag) == "CNPJ"), None)
    return digits(cnpj.text) if cnpj is not None and cnpj.text else None


def parse(xml: str, received_at: datetime, source: str) -> Invoice:
    if re.search(r"<!(DOCTYPE|ENTITY)", xml, re.IGNORECASE):
        raise InvoiceXmlError("XML com DOCTYPE ou ENTITY não é aceito")
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise InvoiceXmlError(f"XML inválido: {exc}") from exc

    inf = _find(root, "infNFSe")
    if inf is None:
        raise InvoiceXmlError("não é uma NFS-e: falta o elemento infNFSe (leiaute da NFS-e Nacional)")
    key = digits(inf.get("Id")) or None
    provider = _party_cnpj(root, "prest") or _party_cnpj(root, "emit")
    amount = _text(root, "vServPrest", "vServ") or _text(root, "vServ")
    return Invoice(
        access_key=key,
        number=_text(root, "nNFSe"),
        issued_at=_text(root, "dhEmi") or _text(root, "dhProc"),
        provider_cnpj=provider,
        taker_cnpj=_party_cnpj(root, "toma"),
        amount_brl=amount,
        description=_text(root, "xDescServ"),
        environment=ENVIRONMENTS.get(_text(root, "tpAmb") or ""),
        xml_sha256=hashlib.sha256(xml.encode()).hexdigest(),
        accepted=False,
        received_at=received_at,
        source=source,
    )


def brl(value: Decimal) -> str:
    """Decimal('1234.5') → 'R$ 1.234,50'"""
    return "R$ " + f"{value:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def _money(value: str | None) -> Decimal | None:
    try:
        return Decimal(value.replace(",", ".")) if value else None
    except InvalidOperation:
        return None


def check(invoice: Invoice, request: InvoiceRequest) -> list[str]:
    """Problemas que impedem aceitar a nota para esta reserva."""
    problems: list[str] = []
    if not invoice.access_key or len(invoice.access_key) != 50:
        problems.append("chave de acesso ausente ou com tamanho diferente de 50 dígitos")
    if not invoice.number:
        problems.append("número da NFS-e ausente")
    if not request.provider_cnpj:
        problems.append("o fornecedor ainda não cadastrou o CNPJ em Empresa")
    elif invoice.provider_cnpj != request.provider_cnpj:
        problems.append(
            f"prestador da nota ({fmt_cnpj(invoice.provider_cnpj)}) não é o fornecedor ({fmt_cnpj(request.provider_cnpj)})"
        )
    if not request.taker_cnpj:
        problems.append("o cliente ainda não cadastrou o CNPJ em Empresa")
    elif invoice.taker_cnpj != request.taker_cnpj:
        problems.append(f"tomador da nota ({fmt_cnpj(invoice.taker_cnpj)}) não é o cliente ({fmt_cnpj(request.taker_cnpj)})")
    amount = _money(invoice.amount_brl)
    if amount is None:
        problems.append("valor do serviço (vServ) ausente")
    elif amount != Decimal(request.amount_brl):
        problems.append(f"valor da nota ({brl(amount)}) diferente do valor da reserva ({brl(Decimal(request.amount_brl))})")
    if request.reference not in (invoice.description or ""):
        problems.append(f"a descrição do serviço não cita a reserva {request.reference}")
    return problems


# ---- XML de exemplo (só demonstração) ------------------------------------------


def sample_xml(r: Reservation, request: InvoiceRequest, now: datetime) -> str:
    """NFS-e de homologação já preenchida com os dados do pedido, para testar o fluxo."""
    prest = request.provider_cnpj or "00000000000000"
    toma = request.taker_cnpj or "00000000000000"
    number = f"{secrets.randbelow(10**6):013d}"
    # chave: município (7) + ambiente gerador (1) + tipo de inscrição (1) + CNPJ (14)
    # + número (13) + AAMM (4) + código numérico (9) + dígito (1) = 50
    key = "3550308" + "2" + "2" + prest + number + now.strftime("%y%m") + f"{secrets.randbelow(10**9):09d}" + "0"
    when = now.strftime("%Y-%m-%dT%H:%M:%S-03:00")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<NFSe xmlns="http://www.sped.fazenda.gov.br/nfse" versao="1.00">
  <infNFSe Id="NFS{key}">
    <xLocEmi>São Paulo</xLocEmi>
    <nNFSe>{int(number)}</nNFSe>
    <dhProc>{when}</dhProc>
    <emit><CNPJ>{prest}</CNPJ><xNome>Fornecedor (exemplo)</xNome></emit>
    <DPS versao="1.00">
      <infDPS Id="DPS{key[:42]}">
        <tpAmb>2</tpAmb>
        <dhEmi>{when}</dhEmi>
        <prest><CNPJ>{prest}</CNPJ></prest>
        <toma><CNPJ>{toma}</CNPJ><xNome>{escape(request.taker_name or "Cliente (exemplo)")}</xNome></toma>
        <!-- código de tributação (cTribNac) omitido: depende do enquadramento fiscal -->
        <serv><cServ><xDescServ>{escape(request.description)}</xDescServ></cServ></serv>
        <valores><vServPrest><vServ>{request.amount_brl}</vServ></vServPrest></valores>
      </infDPS>
    </DPS>
  </infNFSe>
</NFSe>
"""
