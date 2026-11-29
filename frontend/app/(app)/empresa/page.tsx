"use client";

import { Copy, KeyRound, Send } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { RequireAuth } from "@/components/AppShell";
import { Button, Card, CardTitle, ErrorBox, Field, inputClass, Loading, PageHeader } from "@/components/ui";
import { useApi, useResource, type CompanyView, type Delivery, type ErpKey } from "@/lib/api";
import { fmtCnpj } from "@/lib/format";

export default function CompanyPage() {
  return (
    <>
      <PageHeader
        title="Empresa e ERP"
        subtitle="Dados da empresa para a nota fiscal de serviço e a ligação com o ERP. Vale para quando você reserva (cliente) e para quando recebe reservas (fornecedor)."
        aside={<Link href="/integracao-erp" className="text-sm font-semibold text-blue-700 hover:underline">Documentação da integração</Link>}
      />
      <RequireAuth reason="Entre para configurar a empresa.">
        <Content />
      </RequireAuth>
    </>
  );
}

function Content() {
  const { data, error, refresh } = useResource<CompanyView>("/company");
  if (!data) return error ? <ErrorBox message={error} /> : <Loading />;
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <CompanyForm view={data} onSaved={refresh} />
      <div className="space-y-6">
        <ErpKeyCard view={data} onChange={refresh} />
        <WebhookCard view={data} onChange={refresh} />
      </div>
    </div>
  );
}

function CompanyForm({ view, onSaved }: { view: CompanyView; onSaved: () => void }) {
  const api = useApi();
  const c = view.company;
  const [cnpj, setCnpj] = useState(c.cnpj ? fmtCnpj(c.cnpj) : "");
  const [name, setName] = useState(c.legal_name ?? "");
  const [requires, setRequires] = useState(c.requires_invoice);
  const [webhook, setWebhook] = useState(c.webhook_url ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => setSaved(false), [cnpj, name, requires, webhook]);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      await api("/company", {
        method: "PUT",
        body: JSON.stringify({ cnpj: cnpj || null, legal_name: name || null, requires_invoice: requires, webhook_url: webhook || null }),
      });
      setSaved(true);
      onSaved();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardTitle>Empresa</CardTitle>
      <div className="space-y-4 p-5">
        <Field label="CNPJ" hint="Fornecedor: o prestador da NFS-e. Cliente: o tomador.">
          <input className={inputClass} value={cnpj} onChange={(e) => setCnpj(e.target.value)} placeholder="00.000.000/0000-00" inputMode="numeric" />
        </Field>
        <Field label="Razão social">
          <input className={inputClass} value={name} onChange={(e) => setName(e.target.value)} maxLength={150} />
        </Field>
        <label className="flex items-start gap-3 rounded-lg border border-slate-200 p-3">
          <input type="checkbox" className="mt-0.5 h-4 w-4" checked={requires} onChange={(e) => setRequires(e.target.checked)} />
          <span className="text-sm">
            <span className="font-semibold text-slate-900">Minha empresa usa ERP: liberar o pagamento só com a NFS-e</span>
            <span className="mt-0.5 block text-xs text-slate-600">
              Nas suas próximas reservas, o recibo válido não paga o fornecedor na hora: os créditos esperam a nota fiscal de serviço, que a
              plataforma confere (CNPJs, valor e código da reserva) antes de liberar.
            </span>
          </span>
        </label>
        <Field label="URL do webhook (opcional)" hint="HTTPS. A plataforma avisa o seu ERP quando uma nota é pedida, aprovada ou recusada.">
          <input className={inputClass} value={webhook} onChange={(e) => setWebhook(e.target.value)} placeholder="https://erp.suaempresa.com.br/webhooks/icn" />
        </Field>
        <ErrorBox message={error} />
        <div className="flex items-center gap-3">
          <Button disabled={busy} onClick={save}>Salvar</Button>
          {saved && <span className="text-sm text-emerald-700">Salvo.</span>}
        </div>
      </div>
    </Card>
  );
}

function ErpKeyCard({ view, onChange }: { view: CompanyView; onChange: () => void }) {
  const api = useApi();
  const [key, setKey] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function rotate() {
    setBusy(true);
    setError(null);
    try {
      setKey((await api<ErpKey>("/company/erp-key", { method: "POST" })).erp_key);
      onChange();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardTitle>Chave de API do ERP</CardTitle>
      <div className="space-y-3 p-5 text-sm text-slate-700">
        <p>O ERP usa a chave para listar reservas e enviar o XML da NFS-e (<span className="font-mono text-xs">Authorization: Bearer icn_ek_…</span>).</p>
        {key ? (
          <div className="space-y-2">
            <div className="break-all rounded-lg bg-slate-900 p-3 font-mono text-xs text-emerald-300">{key}</div>
            <div className="flex items-center gap-3">
              <Button variant="secondary" onClick={() => navigator.clipboard.writeText(key)}><Copy className="h-4 w-4" /> Copiar</Button>
              <span className="text-xs text-amber-700">Guarde agora: ela não aparece de novo.</span>
            </div>
          </div>
        ) : (
          <p className="text-xs text-slate-500">
            {view.has_erp_key && view.company.erp_key_created_at
              ? `Chave ativa desde ${new Date(view.company.erp_key_created_at).toLocaleString("pt-BR")}. Gerar outra invalida a atual.`
              : "Nenhuma chave gerada."}
          </p>
        )}
        <ErrorBox message={error} />
        <Button variant={view.has_erp_key ? "secondary" : "primary"} disabled={busy} onClick={rotate}>
          <KeyRound className="h-4 w-4" /> {view.has_erp_key ? "Gerar nova chave" : "Gerar chave"}
        </Button>
      </div>
    </Card>
  );
}

function WebhookCard({ view, onChange }: { view: CompanyView; onChange: () => void }) {
  const api = useApi();
  const [result, setResult] = useState<Delivery | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const c = view.company;

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardTitle>Webhook</CardTitle>
      <div className="space-y-3 p-5 text-sm text-slate-700">
        {!c.webhook_url ? (
          <p className="text-xs text-slate-500">Cadastre a URL do webhook em Empresa para receber os avisos.</p>
        ) : (
          <>
            <div className="text-xs">Avisos vão para <span className="break-all font-mono">{c.webhook_url}</span></div>
            <Field label="Segredo da assinatura" hint="Confira o cabeçalho X-ICN-Signature com HMAC-SHA256 deste segredo.">
              <div className="break-all rounded-lg bg-slate-100 p-2 font-mono text-xs">{c.webhook_secret}</div>
            </Field>
            <div className="flex flex-wrap gap-2">
              <Button
                variant="secondary"
                disabled={busy}
                onClick={() => run(async () => setResult(await api<Delivery>("/company/webhook-test", { method: "POST" })))}
              >
                <Send className="h-4 w-4" /> Enviar teste
              </Button>
              <Button
                variant="secondary"
                disabled={busy}
                onClick={() => run(async () => { await api("/company/webhook-secret", { method: "POST" }); onChange(); })}
              >
                Trocar segredo
              </Button>
            </div>
            {result && (
              <div className={`text-xs ${result.delivered ? "text-emerald-700" : "text-red-700"}`}>
                {result.delivered
                  ? `Entregue (HTTP ${result.status_code}).`
                  : `Não entregue: ${result.status_code ? `HTTP ${result.status_code}` : result.error}.`}
              </div>
            )}
          </>
        )}
        <ErrorBox message={error} />
      </div>
    </Card>
  );
}
