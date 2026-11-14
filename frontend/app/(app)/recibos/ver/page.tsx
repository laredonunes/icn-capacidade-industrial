"use client";

import { ShieldAlert, ShieldCheck } from "lucide-react";
import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { Card, ErrorBox, Loading, PageHeader } from "@/components/ui";
import { useResource, type ReceiptCheck } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";

const OUTCOME = { completed: "concluído", cancelled: "cancelado", failed: "falhou" };

export default function Page() {
  return (
    <Suspense fallback={<Loading />}>
      <ReceiptPage />
    </Suspense>
  );
}

function ReceiptPage() {
  const id = useSearchParams().get("id") ?? "";
  const { data, error } = useResource<ReceiptCheck>(`/public/receipts/${id}`);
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
    ["Duração", `${Math.round(r.duration_s / 60)} min`],
    ["Resultado", `${OUTCOME[r.outcome]} · ${(r.final_progress * 100).toFixed(0)}%`],
    ["Amostras de telemetria", String(r.telemetry_samples)],
    ["Hash do recibo", r.receipt_sha256],
  ];
  return (
    <>
      <PageHeader title="Prova de produção" subtitle="Recibo emitido pelo conector ao fim do trabalho e conferido pela plataforma." />
      <Card className="max-w-3xl">
        <div className={`flex items-center gap-3 border-b px-5 py-4 ${data.valid ? "border-emerald-100 bg-emerald-50" : "border-red-100 bg-red-50"}`}>
          {data.valid ? <ShieldCheck className="h-6 w-6 text-emerald-600" /> : <ShieldAlert className="h-6 w-6 text-red-600" />}
          <div>
            <div className={`font-display font-semibold ${data.valid ? "text-emerald-800" : "text-red-800"}`}>{data.valid ? "Recibo válido" : "Recibo inválido"}</div>
            {!data.valid && <div className="text-sm text-red-700">{data.problems.join("; ")}</div>}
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
    </>
  );
}
