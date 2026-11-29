"use client";

import { CheckCircle2, Download, FileText, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Button, ErrorBox } from "@/components/ui";
import { useApi, useApiText, type InvoiceCheck, type Reservation } from "@/lib/api";
import { fmtBrl, fmtCnpj, shortHash } from "@/lib/format";

/** Nota fiscal de serviço de uma reserva de cliente com ERP.
 *  Fornecedor: vê o que a nota precisa ter e envia o XML. Cliente: acompanha. */
export function InvoicePanel({ r, role, onChange }: { r: Reservation; role: "provider" | "consumer"; onChange: () => void }) {
  if (!r.requires_invoice || (!r.invoice_request && !r.invoice)) return null;
  const req = r.invoice_request;
  const inv = r.invoice;
  const waiting = r.state === "awaiting_invoice";
  return (
    <div className="mt-2 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700">
      <div className="mb-2 flex items-center gap-1.5 font-semibold text-slate-900">
        <FileText className="h-3.5 w-3.5" /> Nota fiscal de serviço (NFS-e)
        <Link href="/integracao-erp" className="ml-auto font-normal text-blue-700 hover:underline">como funciona</Link>
      </div>
      {inv?.accepted ? (
        <div className="space-y-1">
          <div className="flex items-center gap-1.5 font-semibold text-emerald-700">
            <CheckCircle2 className="h-3.5 w-3.5" /> NFS-e nº {inv.number} conferida: pagamento liberado ao fornecedor
          </div>
          <div>Chave de acesso <span className="font-mono">{inv.access_key}</span></div>
          <div>
            {fmtBrl(inv.amount_brl)} · prestador {fmtCnpj(inv.provider_cnpj)} · tomador {fmtCnpj(inv.taker_cnpj)}
            {inv.environment && ` · ${inv.environment}`} · enviada pelo {inv.source === "erp" ? "ERP" : "site"}
          </div>
          <div className="text-slate-500">XML sha256 {shortHash(inv.xml_sha256)}{!inv.signature_checked && " · demonstração: assinatura digital não conferida"}</div>
        </div>
      ) : (
        req && (
          <>
            <p className="mb-2">
              {role === "provider"
                ? "A impressão terminou com recibo válido. O cliente usa ERP: o pagamento sai quando você enviar a NFS-e com estes dados."
                : "A impressão terminou com recibo válido. Seus créditos continuam bloqueados até o fornecedor enviar a NFS-e e ela ser conferida."}
            </p>
            <dl className="grid gap-x-4 gap-y-1 sm:grid-cols-2">
              <Item k="Prestador (CNPJ)" v={fmtCnpj(req.provider_cnpj)} />
              <Item k="Tomador (CNPJ)" v={`${fmtCnpj(req.taker_cnpj)}${req.taker_name ? ` · ${req.taker_name}` : ""}`} />
              <Item k="Valor do serviço" v={fmtBrl(req.amount_brl)} />
              <Item k="Citar na descrição" v={req.reference} />
            </dl>
            <div className="mt-1 text-slate-500">Descrição sugerida: {req.description}</div>
          </>
        )
      )}
      {inv && !inv.accepted && (
        <div className="mt-2 rounded-md border border-red-200 bg-red-50 p-2 text-red-800">
          <div className="flex items-center gap-1.5 font-semibold"><TriangleAlert className="h-3.5 w-3.5" /> Última nota enviada foi recusada</div>
          <ul className="mt-1 list-disc pl-5">{inv.problems.map((p) => <li key={p}>{p}</li>)}</ul>
        </div>
      )}
      {waiting && role === "provider" && <SendInvoice r={r} onChange={onChange} />}
    </div>
  );
}

function Item({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex gap-2">
      <dt className="text-slate-500">{k}</dt>
      <dd className="font-mono text-slate-900">{v}</dd>
    </div>
  );
}

function SendInvoice({ r, onChange }: { r: Reservation; onChange: () => void }) {
  const api = useApi();
  const apiText = useApiText();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function send(xml: string) {
    setBusy(true);
    setError(null);
    try {
      const check = await api<InvoiceCheck>(`/reservations/${r.reservation_id}/invoice`, { method: "POST", body: JSON.stringify({ xml }) });
      if (!check.accepted) setError(`Nota recusada: ${check.problems.join("; ")}`);
      onChange();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function sample() {
    setBusy(true);
    setError(null);
    try {
      const xml = await apiText(`/reservations/${r.reservation_id}/invoice-sample`);
      const url = URL.createObjectURL(new Blob([xml], { type: "application/xml" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = `nfse-exemplo-${r.invoice_request?.reference ?? r.reservation_id}.xml`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mt-3 space-y-2">
      <div className="flex flex-wrap gap-2">
        <label className={`inline-flex cursor-pointer items-center gap-2 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-700 ${busy ? "opacity-50" : ""}`}>
          <FileText className="h-3.5 w-3.5" /> Enviar XML da NFS-e
          <input
            type="file"
            accept=".xml,application/xml,text/xml"
            className="hidden"
            disabled={busy}
            onChange={async (e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (file) await send(await file.text());
            }}
          />
        </label>
        <Button variant="secondary" className="!px-3 !py-1.5 !text-xs" disabled={busy} onClick={sample}>
          <Download className="h-3.5 w-3.5" /> Baixar NFS-e de exemplo (demonstração)
        </Button>
      </div>
      <p className="text-slate-500">Na demonstração, baixe a NFS-e de exemplo, já preenchida com os dados acima, e envie de volta. Pela API, o ERP envia o XML sozinho.</p>
      {error && <ErrorBox message={error} />}
    </div>
  );
}
