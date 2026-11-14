"use client";

import { Download, Plug, Printer as PrinterIcon, Wrench } from "lucide-react";
import Link from "next/link";
import { RequireAuth } from "@/components/AppShell";
import { Badge, Card, CardTitle, Dot, Empty, ErrorBox, LinkButton, Loading, MachineBadge, PageHeader } from "@/components/ui";
import { useResource, type ConnectorView, type Printer } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";

const RELEASES = "https://github.com/laredonunes/icn-capacidade-industrial/releases/latest";

export default function ProviderPage() {
  return (
    <>
      <PageHeader
        title="Minhas máquinas"
        subtitle="Instale o conector no computador da oficina, ligue-o à sua conta e complete os dados de cada máquina para publicar no marketplace."
        aside={<LinkButton href={RELEASES} variant="secondary"><Download className="h-4 w-4" /> Baixar o conector</LinkButton>}
      />
      <RequireAuth reason="Entre para gerenciar suas máquinas.">
        <Content />
      </RequireAuth>
    </>
  );
}

function Content() {
  const { data, error, loading } = useResource<ConnectorView[]>("/connectors", 10_000);
  if (loading && !data) return <Loading />;
  return (
    <>
      <ErrorBox message={error} />
      {!data?.length ? (
        <Empty title="Nenhum conector ligado à sua conta">
          <ol className="mx-auto mt-3 max-w-md list-decimal space-y-1 text-left">
            <li><a href={RELEASES} className="font-semibold text-blue-700 underline">Baixe o ICN Conector</a> (Windows ou Linux) e abra.</li>
            <li>Clique em <b>Conectar à conta</b>. O app mostra um código e abre esta plataforma.</li>
            <li>Confirme o código. Suas impressoras aparecem aqui.</li>
          </ol>
        </Empty>
      ) : (
        data.map(({ connector, online, printers }) => (
          <Card key={connector.connector_id}>
            <CardTitle
              aside={
                <span className="flex items-center gap-2 text-xs text-slate-500">
                  <Dot on={online} /> {online ? "online" : connector.last_seen ? `visto ${fmtDateTime(connector.last_seen)}` : "nunca conectou"}
                  {connector.version && <span className="font-mono">v{connector.version}</span>}
                </span>
              }
            >
              <span className="inline-flex items-center gap-2"><Plug className="h-4 w-4 text-slate-400" /> {connector.name}</span>
            </CardTitle>
            {printers.length === 0 ? (
              <div className="px-5 py-8 text-center text-sm text-slate-500">Adicione impressoras no app do conector.</div>
            ) : (
              <div className="divide-y divide-slate-100">
                {printers.map((p) => <PrinterRow key={p.printer_id} p={p} online={online} />)}
              </div>
            )}
          </Card>
        ))
      )}
    </>
  );
}

function missing(p: Printer): string[] {
  const out = [];
  if (!p.price_per_hour) out.push("preço");
  if (!p.region) out.push("região");
  if (!p.availability.length) out.push("agenda");
  return out;
}

function PrinterRow({ p, online }: { p: Printer; online: boolean }) {
  const Icon = p.kind === "cnc" ? Wrench : PrinterIcon;
  const todo = missing(p);
  const job = p.status?.job;
  return (
    <Link href={`/fornecedor/impressora?id=${p.printer_id}`} className="flex flex-col gap-3 px-5 py-4 hover:bg-slate-50 md:flex-row md:items-center md:justify-between">
      <div className="flex min-w-0 items-center gap-3">
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-600"><Icon className="h-4 w-4" /></div>
        <div className="min-w-0">
          <div className="truncate text-sm font-semibold text-slate-900">{p.name}</div>
          <div className="truncate text-xs text-slate-500">
            {p.model || p.adapter} · <span className="font-mono">{p.local_id}</span>
            {job?.file_name && ["working", "paused"].includes(p.status?.state ?? "") && ` · ${job.file_name} ${(job.progress * 100).toFixed(0)}%`}
          </div>
        </div>
      </div>
      <div className="flex shrink-0 flex-wrap items-center gap-2">
        <MachineBadge online={online && !!p.status} state={p.status?.state ?? null} />
        {p.published ? <Badge tone="green">Publicada · {p.price_per_hour} cr/h</Badge> : todo.length ? <Badge tone="amber">Falta {todo.join(", ")}</Badge> : <Badge>Não publicada</Badge>}
        <span className="text-sm font-semibold text-blue-700">Editar →</span>
      </div>
    </Link>
  );
}
