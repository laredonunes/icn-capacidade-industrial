"use client";

import { useState } from "react";
import { RequireAuth } from "@/components/AppShell";
import { Button, Card, CardTitle, ErrorBox, inputClass, Loading, PageHeader, Stat } from "@/components/ui";
import { useApi, useResource, type WalletView } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";

const KIND: Record<string, string> = {
  purchase: "Compra de créditos",
  hold: "Bloqueio para reserva",
  refund: "Devolução",
  release: "Liberação",
  earn: "Recebido por produção",
};

export default function WalletPage() {
  return (
    <>
      <PageHeader
        title="Carteira de créditos"
        subtitle="1 crédito = 1 unidade de hora-máquina na tabela do fornecedor. Créditos servem só para reservar; não são investimento nem podem ser negociados."
      />
      <RequireAuth reason="Entre para ver seu saldo.">
        <Content />
      </RequireAuth>
    </>
  );
}

function Content() {
  const api = useApi();
  const { data, error, refresh } = useResource<WalletView>("/wallet");
  const [amount, setAmount] = useState("50");
  const [busy, setBusy] = useState(false);
  const [buyError, setBuyError] = useState<string | null>(null);

  async function buy() {
    setBusy(true);
    setBuyError(null);
    try {
      await api("/wallet/purchase", { method: "POST", body: JSON.stringify({ credits: Number(amount) }) });
      refresh();
    } catch (err) {
      setBuyError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (error) return <ErrorBox message={error} />;
  if (!data) return <Loading />;
  const { wallet, entries } = data;

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_1.5fr]">
      <div className="space-y-6">
        <Card className="grid grid-cols-2 gap-6 p-5">
          <Stat label="Disponível" value={wallet.balance} accent />
          <Stat label="Bloqueado em reservas" value={wallet.held} />
        </Card>
        <Card>
          <CardTitle aside={<span className="rounded bg-amber-100 px-2 py-0.5 text-[11px] font-semibold text-amber-800">pagamento simulado</span>}>
            Comprar créditos
          </CardTitle>
          <div className="space-y-4 p-5">
            <div className="flex gap-2">
              {[20, 50, 100, 200].map((n) => (
                <button key={n} type="button" onClick={() => setAmount(String(n))} className={`flex-1 rounded-lg border py-2 font-mono text-sm ${amount === String(n) ? "border-blue-600 bg-blue-50 text-blue-700" : "border-slate-300 text-slate-700 hover:bg-slate-50"}`}>
                  {n}
                </button>
              ))}
            </div>
            <input value={amount} onChange={(e) => setAmount(e.target.value.replace(/\D/g, ""))} inputMode="numeric" className={inputClass} aria-label="Quantidade de créditos" />
            <Button className="w-full" onClick={buy} disabled={busy || !Number(amount)}>
              {busy ? "Processando…" : `Comprar ${amount || 0} créditos`}
            </Button>
            <p className="text-xs text-slate-500">Nesta versão de demonstração a compra é simulada e o saldo entra na hora. O próximo passo é Pix de teste.</p>
            <ErrorBox message={buyError} />
          </div>
        </Card>
      </div>
      <Card>
        <CardTitle>Extrato</CardTitle>
        {entries.length === 0 ? (
          <div className="px-5 py-10 text-center text-sm text-slate-500">Nenhuma movimentação ainda.</div>
        ) : (
          <table className="w-full text-sm">
            <tbody className="divide-y divide-slate-100">
              {entries.map((e) => (
                <tr key={e.entry_id}>
                  <td className="px-5 py-3 font-mono text-xs text-slate-500">{fmtDateTime(e.created_at)}</td>
                  <td className="px-5 py-3 text-slate-800">{KIND[e.kind] ?? e.kind}</td>
                  <td className={`px-5 py-3 text-right font-mono font-semibold tabular-nums ${e.amount >= 0 ? "text-emerald-700" : "text-slate-900"}`}>
                    {e.amount > 0 ? "+" : ""}{e.amount}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  );
}
