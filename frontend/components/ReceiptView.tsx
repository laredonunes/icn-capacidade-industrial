"use client";

import { ExternalLink, ShieldAlert, ShieldCheck } from "lucide-react";
import { Card, ErrorBox, Loading } from "@/components/ui";
import { API_URL, useResource, type ReceiptCheck } from "@/lib/api";
import { fmtDateTime, fmtDuration } from "@/lib/format";

const OUTCOME = { completed: "concluído", cancelled: "cancelado", failed: "falhou" };

/** Recibo de produção conferido pela plataforma. Não pede login: usa GET /public/receipts/{id}. */
export function ReceiptView({ id }: { id: string }) {
  const { data, error } = useResource<ReceiptCheck>(id ? `/public/receipts/${encodeURIComponent(id)}` : null);
  if (!id) return <ErrorBox message="Falta o código da reserva no endereço (?id=...)." />;
  if (error) return <ErrorBox message={error} />;
  if (!data) return <Loading />;
  const r = data.receipt;
  const rows: [string, string][] = [
    ["Reserva", data.reservation_id],
    ["Máquina", data.printer_id],
    ["Arquivo", r.file_name],
    ["SHA-256 do arquivo", r.file_sha256],
    ["Início", fmtDateTime(r.started_at)],
    ["Fim", fmtDateTime(r.finished_at)],
    ["Duração", r.duration_s < 60 ? `${Math.round(r.duration_s)} s` : fmtDuration(r.duration_s)],
    ["Resultado", `${OUTCOME[r.outcome]} · ${(r.final_progress * 100).toFixed(0)}%`],
    ["Amostras de telemetria", String(r.telemetry_samples)],
    ...(r.telemetry_sha256 ? ([["SHA-256 da telemetria", r.telemetry_sha256]] as [string, string][]) : []),
    ["Hash do recibo", r.receipt_sha256],
  ];
  const jsonUrl = `${API_URL}/public/receipts/${data.reservation_id}`;
  return (
    <div className="max-w-3xl space-y-4">
      <Card>
        <div className={`flex items-center gap-3 border-b px-5 py-4 ${data.valid ? "border-emerald-100 bg-emerald-50" : "border-red-100 bg-red-50"}`}>
          {data.valid ? <ShieldCheck className="h-6 w-6 text-emerald-600" /> : <ShieldAlert className="h-6 w-6 text-red-600" />}
          <div>
            <div className={`font-display font-semibold ${data.valid ? "text-emerald-800" : "text-red-800"}`}>{data.valid ? "Recibo válido" : "Recibo inválido"}</div>
            {data.valid ? (
              <div className="text-sm text-emerald-800">O hash do recibo, a máquina, o arquivo e a reserva conferem.</div>
            ) : (
              <div className="text-sm text-red-700">{data.problems.join("; ")}</div>
            )}
          </div>
        </div>
        <dl className="divide-y divide-slate-100">
          {rows.map(([k, v]) => (
            <div key={k} className="grid gap-1 px-5 py-3 sm:grid-cols-[200px_1fr]">
              <dt className="text-xs font-medium text-slate-500">{k}</dt>
              <dd className="break-all font-mono text-sm text-slate-900">{v}</dd>
            </div>
          ))}
        </dl>
      </Card>
      <Card className="space-y-2 px-5 py-4 text-sm text-slate-700">
        <div className="font-display font-semibold text-slate-900">Confira você mesmo</div>
        <p>
          O SHA-256 do arquivo é o do G-code que a máquina executou. Com o arquivo em mãos, calcule o hash e compare com o
          valor acima:
        </p>
        <pre className="overflow-x-auto rounded-lg bg-slate-950 p-3 font-mono text-xs text-slate-200">
{`sha256sum ${r.file_name}                              # Linux e macOS
Get-FileHash ${r.file_name} -Algorithm SHA256         # Windows (PowerShell)`}
        </pre>
        <a href={jsonUrl} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 font-semibold text-blue-700 hover:underline">
          Ver o recibo em JSON <ExternalLink className="h-3.5 w-3.5" />
        </a>
      </Card>
    </div>
  );
}
