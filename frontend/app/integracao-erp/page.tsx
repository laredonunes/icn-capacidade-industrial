import { ArrowLeft, Layers } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

export const metadata = { title: "Integração com ERP · ICN Capacidade Industrial" };

const API = (process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");

const TOC = [
  ["visao", "Visão geral"],
  ["comecar", "Para começar"],
  ["estados", "Estados da reserva"],
  ["auth", "Autenticação"],
  ["api", "API do ERP"],
  ["webhooks", "Webhooks"],
  ["conferencia", "Conferência da NFS-e"],
  ["erros", "Erros"],
  ["demo", "Demonstração e limites"],
] as const;

export default function ErpDocsPage() {
  return (
    <div className="min-h-screen bg-slate-50">
      <header className="bg-slate-950 text-white">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-5">
          <Link href="/" className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-600">
              <Layers className="h-4 w-4 text-white" />
            </div>
            <span className="font-display text-lg font-bold tracking-tight">ICN Capacidade Industrial</span>
          </Link>
          <Link href="/empresa" className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm font-semibold hover:bg-slate-800">
            Configurar minha empresa
          </Link>
        </div>
        <div className="mx-auto max-w-6xl px-6 pb-10 pt-4">
          <p className="text-sm font-semibold uppercase tracking-wider text-blue-400">Documentação</p>
          <h1 className="mt-2 font-display text-3xl font-bold">Integração com ERP: pagamento aprovado pela nota fiscal de serviço</h1>
          <p className="mt-3 max-w-3xl text-slate-300">
            Para clientes com ERP, o pagamento ao fornecedor não sai só com o recibo de produção: sai quando a NFS-e emitida pelo fornecedor é
            conferida contra a reserva. O ERP do cliente recebe a nota e a prova de produção juntas; o ERP do fornecedor descobre o que faturar
            e envia o XML sozinho.
          </p>
        </div>
      </header>

      <div className="mx-auto grid max-w-6xl gap-10 px-6 py-10 lg:grid-cols-[200px_1fr]">
        <nav className="hidden lg:block">
          <div className="sticky top-6 space-y-1 text-sm">
            {TOC.map(([id, label]) => (
              <a key={id} href={`#${id}`} className="block rounded-md px-2 py-1 text-slate-600 hover:bg-white hover:text-slate-900">{label}</a>
            ))}
          </div>
        </nav>

        <main className="min-w-0 space-y-12 text-[15px] leading-relaxed text-slate-700">
          <Section id="visao" title="Visão geral">
            <Pre>{`conector envia recibo válido
        │
        ▼
 aguardando nota (awaiting_invoice) ── webhook invoice.requested ──▶ ERP do fornecedor e ERP do cliente
        │                                   (CNPJs, valor, código da reserva)
        ▼
 fornecedor emite a NFS-e e envia o XML  (site ou POST /erp/reservations/{id}/invoice)
        │
        ├─ não confere ──▶ continua aguardando ── webhook invoice.rejected (com os problemas)
        ▼
 confere ──▶ concluída (completed): créditos pagos ao fornecedor ── webhook invoice.approved`}</Pre>
            <p>
              Três provas ficam ligadas no mesmo registro: a <b>fiscal</b> (a NFS-e), a <b>de execução</b> (o recibo com o hash do G-code e da
              telemetria) e a <b>financeira</b> (o pagamento em créditos). Clientes sem a opção ligada continuam como antes: o recibo válido paga o
              fornecedor na hora.
            </p>
          </Section>

          <Section id="comecar" title="Para começar">
            <ol className="list-decimal space-y-2 pl-5">
              <li>
                <b>Cliente</b>: em <Link className="text-blue-700 underline" href="/empresa">Empresa e ERP</Link>, cadastre CNPJ e razão social e
                marque <i>liberar o pagamento só com a NFS-e</i>. Vale para as reservas feitas daí em diante.
              </li>
              <li>
                <b>Fornecedor</b>: cadastre o CNPJ que emite as notas. Sem ele, nenhuma nota é aceita. No marketplace, as máquinas de
                fornecedores com CNPJ aparecem com <i>Emite NFS-e</i>; se o cliente exige nota e o fornecedor não emite, a página da máquina
                avisa antes da reserva.
              </li>
              <li><b>Os dois, opcional</b>: cadastre a URL do webhook (HTTPS) e gere a chave de API do ERP.</li>
            </ol>
            <p>Sem ERP integrado, o fornecedor também pode enviar o XML pela página da máquina, em <i>Reservas recebidas</i>.</p>
          </Section>

          <Section id="estados" title="Estados da reserva">
            <Table
              head={["Estado", "Significado"]}
              rows={[
                ["booked / ready", "reservada; esperando o arquivo ou o horário"],
                ["dispatched / running", "na máquina"],
                ["awaiting_invoice", "recibo válido; créditos bloqueados até a NFS-e ser aceita. Não pode ser cancelada."],
                ["completed", "pago ao fornecedor (com a NFS-e, quando exigida)"],
                ["cancelled / failed", "créditos devolvidos ao cliente"],
              ]}
            />
          </Section>

          <Section id="auth" title="Autenticação">
            <p>
              Gere a chave em <i>Empresa e ERP</i>. Ela aparece uma única vez e começa com <Code>icn_ek_</Code>. Gerar outra invalida a anterior.
              Envie em todas as chamadas:
            </p>
            <Pre>{`Authorization: Bearer icn_ek_...`}</Pre>
            <p>A mesma chave serve para os dois papéis: a API devolve cada reserva com <Code>role</Code> igual a <Code>provider</Code> ou <Code>consumer</Code>.</p>
          </Section>

          <Section id="api" title="API do ERP">
            <p>URL base: <Code>{API}</Code></p>
            <Table
              head={["Rota", "Quem", "O que faz"]}
              rows={[
                ["GET /erp/reservations?state=awaiting_invoice&role=provider", "fornecedor", "notas a emitir"],
                ["GET /erp/reservations?role=consumer", "cliente", "reservas da empresa, com nota e recibo"],
                ["GET /erp/reservations/{id}", "os dois", "uma reserva"],
                ["POST /erp/reservations/{id}/invoice", "fornecedor", "envia o XML da NFS-e emitida"],
              ]}
            />
            <h3 className="font-semibold text-slate-900">Notas a emitir (ERP do fornecedor)</h3>
            <Pre>{`curl -H "Authorization: Bearer $ICN_ERP_KEY" \\
  "${API}/erp/reservations?state=awaiting_invoice&role=provider"`}</Pre>
            <p>Cada item traz o pedido de nota:</p>
            <Pre>{`{
  "role": "provider",
  "reservation_id": "8f3c2a91d0e44b7c9a1f5e6d7c8b9a01",
  "reference": "ICN-8F3C2A91",
  "state": "awaiting_invoice",
  "start": "2026-11-16T17:00:00+00:00",
  "end": "2026-11-16T19:00:00+00:00",
  "cost_credits": 20,
  "amount_brl": "20.00",
  "receipt_url": "https://.../recibos/ver/?id=8f3c...",
  "receipt_sha256": "5be1...",
  "invoice_request": {
    "provider_cnpj": "11222333000181",
    "taker_cnpj": "44555666000181",
    "taker_name": "Cliente Indústria SA",
    "amount_brl": "20.00",
    "reference": "ICN-8F3C2A91",
    "description": "Impressão 3D sob encomenda (2 h-máquina, arquivo peca.gcode). Reserva ICN-8F3C2A91. ...",
    "requested_at": "2026-11-16T19:02:10+00:00"
  },
  "invoice": null
}`}</Pre>
            <h3 className="font-semibold text-slate-900">Enviar a NFS-e emitida</h3>
            <Pre>{`curl -X POST -H "Authorization: Bearer $ICN_ERP_KEY" -H "Content-Type: application/json" \\
  -d "$(jq -n --rawfile xml nfse.xml '{xml: $xml}')" \\
  "${API}/erp/reservations/8f3c2a91d0e44b7c9a1f5e6d7c8b9a01/invoice"`}</Pre>
            <p>Resposta (200), aceita ou não:</p>
            <Pre>{`{ "accepted": false,
  "problems": ["valor da nota (R$ 25.00) diferente do valor da reserva (R$ 20.00)"],
  "reservation": { ... } }`}</Pre>
            <p>Uma nota recusada pode ser corrigida e enviada de novo. Depois de aceita, novos envios recebem 409.</p>
          </Section>

          <Section id="webhooks" title="Webhooks">
            <p>
              Quando a URL está cadastrada, a plataforma faz <Code>POST</Code> com JSON para o fornecedor e para o cliente da reserva. Entrega de
              melhor esforço: uma tentativa, com 3 s de limite. Use a API para conferir o estado e não dependa só do aviso.
            </p>
            <Table
              head={["Evento", "Quando"]}
              rows={[
                ["invoice.requested", "recibo válido: a reserva espera a NFS-e"],
                ["invoice.rejected", "uma NFS-e enviada não conferiu (data.invoice.problems)"],
                ["invoice.approved", "NFS-e aceita; pagamento liberado"],
                ["ping", "botão Enviar teste, em Empresa e ERP"],
              ]}
            />
            <Pre>{`POST /webhooks/icn HTTP/1.1
Content-Type: application/json
X-ICN-Event: invoice.approved
X-ICN-Timestamp: 1795370530
X-ICN-Signature: sha256=3f1c...

{ "id": "evt_...", "event": "invoice.approved", "created_at": "...",
  "data": { "role": "consumer", "reservation_id": "...", "reference": "ICN-8F3C2A91",
            "state": "completed", "invoice": { "number": "1234", "access_key": "...", ... }, ... } }`}</Pre>
            <h3 className="font-semibold text-slate-900">Conferir a assinatura</h3>
            <p>
              A assinatura é HMAC-SHA256, com o segredo do webhook (<Code>whsec_...</Code>), sobre <Code>{"<X-ICN-Timestamp>.<corpo cru>"}</Code>.
              Recuse avisos com o horário muito antigo.
            </p>
            <Pre>{`# Python
import hashlib, hmac, time

def valid(secret: str, headers: dict, body: bytes) -> bool:
    ts = headers["X-ICN-Timestamp"]
    if abs(time.time() - int(ts)) > 300:
        return False
    expected = "sha256=" + hmac.new(secret.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, headers["X-ICN-Signature"])`}</Pre>
            <Pre>{`// Node.js
import { createHmac, timingSafeEqual } from "node:crypto";

function valid(secret, headers, rawBody) {
  const ts = headers["x-icn-timestamp"];
  if (Math.abs(Date.now() / 1000 - Number(ts)) > 300) return false;
  const expected = "sha256=" + createHmac("sha256", secret).update(\`\${ts}.\`).update(rawBody).digest("hex");
  const got = headers["x-icn-signature"] ?? "";
  return expected.length === got.length && timingSafeEqual(Buffer.from(expected), Buffer.from(got));
}`}</Pre>
          </Section>

          <Section id="conferencia" title="Conferência da NFS-e">
            <p>O XML segue o leiaute da NFS-e Nacional. A plataforma lê estes elementos, sem depender do namespace:</p>
            <Table
              head={["Elemento", "Regra"]}
              rows={[
                ["infNFSe/@Id", "chave de acesso com 50 dígitos"],
                ["nNFSe", "número presente"],
                ["prest/CNPJ (ou emit/CNPJ)", "igual ao CNPJ do fornecedor"],
                ["toma/CNPJ", "igual ao CNPJ do cliente"],
                ["vServPrest/vServ", "igual ao valor da reserva"],
                ["xDescServ", "cita o código da reserva (ex.: ICN-8F3C2A91)"],
                ["tpAmb", "lido e mostrado (1 = produção, 2 = homologação)"],
              ]}
            />
            <p>XML com DOCTYPE ou ENTITY é recusado. O limite é 200 kB. O SHA-256 do XML fica guardado na reserva.</p>
          </Section>

          <Section id="erros" title="Erros">
            <Table
              head={["HTTP", "Quando"]}
              rows={[
                ["401", "chave ausente, inválida ou trocada"],
                ["404", "reserva de outra conta, ou o cliente tentando enviar a nota"],
                ["409", "a reserva não está esperando nota (ainda imprimindo, já paga, cancelada)"],
                ["422", "XML ilegível, sem infNFSe ou com DOCTYPE; CNPJ ou URL inválidos em Empresa"],
              ]}
            />
            <p>O corpo do erro é <Code>{`{"detail": "mensagem em português"}`}</Code>.</p>
          </Section>

          <Section id="demo" title="Demonstração e limites">
            <ul className="list-disc space-y-2 pl-5">
              <li>
                A compra de créditos é simulada e, aqui, <b>1 crédito = R$ 1,00</b>. Nota fiscal de verdade só faz sentido com pagamento de
                verdade.
              </li>
              <li>
                Na página da máquina, o fornecedor pode baixar uma <b>NFS-e de exemplo</b> (homologação), já preenchida com os dados do pedido,
                para testar o fluxo de ponta a ponta.
              </li>
              <li>A assinatura digital do XML <b>não é conferida</b> e notas de homologação são aceitas.</li>
              <li>Não há prazo para a nota: os créditos ficam bloqueados até ela chegar.</li>
              <li>Webhook sem nova tentativa em caso de falha.</li>
              <li>
                O enquadramento fiscal da impressão sob encomenda (serviço com ISS ou industrialização) e o código de tributação dependem do caso e
                devem ser definidos com a contabilidade.
              </li>
            </ul>
            <p className="font-semibold text-slate-900">Próximos passos</p>
            <ul className="list-disc space-y-2 pl-5">
              <li>Consultar a nota pela chave de acesso no Ambiente de Dados Nacional (ADN) e validar a assinatura.</li>
              <li>Recusar a mesma chave de acesso em duas reservas; prazo para a nota, com aviso.</li>
              <li>Fila com novas tentativas para os webhooks.</li>
              <li>Conectores prontos para ERPs de mercado, sobre esta mesma API.</li>
            </ul>
          </Section>

          <Link href="/" className="inline-flex items-center gap-2 text-sm font-semibold text-blue-700 hover:underline">
            <ArrowLeft className="h-4 w-4" /> Voltar ao início
          </Link>
        </main>
      </div>
    </div>
  );
}

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section id={id} className="scroll-mt-6 space-y-4">
      <h2 className="font-display text-xl font-bold text-slate-900">{title}</h2>
      {children}
    </section>
  );
}

function Pre({ children }: { children: string }) {
  return <pre className="overflow-x-auto rounded-lg bg-slate-900 p-4 font-mono text-xs leading-relaxed text-slate-100">{children}</pre>;
}

function Code({ children }: { children: ReactNode }) {
  return <code className="rounded bg-slate-200/70 px-1.5 py-0.5 font-mono text-[13px] text-slate-900">{children}</code>;
}

function Table({ head, rows }: { head: string[]; rows: string[][] }) {
  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
      <table className="w-full text-left text-sm">
        <thead className="bg-slate-50 text-xs uppercase tracking-wider text-slate-500">
          <tr>{head.map((h) => <th key={h} className="px-4 py-2.5 font-semibold">{h}</th>)}</tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {rows.map((row) => (
            <tr key={row[0]}>
              {row.map((cell, i) => (
                <td key={i} className={`px-4 py-2.5 align-top ${i === 0 ? "whitespace-nowrap font-mono text-xs text-slate-900" : ""}`}>{cell}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
