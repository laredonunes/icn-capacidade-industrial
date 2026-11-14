"use client";

import { CheckCircle2, Plug } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { RequireAuth } from "@/components/AppShell";
import { Button, Card, ErrorBox, Field, inputClass, Loading, PageHeader } from "@/components/ui";
import { useApi } from "@/lib/api";

export default function ConnectPage() {
  return (
    <>
      <PageHeader title="Conectar um conector" subtitle="Confirme o código que aparece no app do conector para ligá-lo à sua conta." />
      <RequireAuth reason="Entre na conta que vai receber as máquinas deste conector.">
        <Suspense fallback={<Loading />}>
          <Form />
        </Suspense>
      </RequireAuth>
    </>
  );
}

function Form() {
  const api = useApi();
  const [code, setCode] = useState(useSearchParams().get("codigo") ?? "");
  const [name, setName] = useState("Minha oficina");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function confirm() {
    setBusy(true);
    setError(null);
    try {
      await api("/pair/confirm", { method: "POST", body: JSON.stringify({ user_code: code.trim(), name: name.trim() || "Meu conector" }) });
      setDone(true);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (done) {
    return (
      <Card className="mx-auto max-w-lg p-8 text-center">
        <CheckCircle2 className="mx-auto h-10 w-10 text-emerald-600" />
        <h2 className="mt-4 font-display text-lg font-semibold text-slate-900">Conector ligado à sua conta</h2>
        <p className="mt-2 text-sm text-slate-600">Em alguns segundos o app do conector mostra “online”, e as impressoras aparecem em Minhas máquinas.</p>
        <Link href="/fornecedor" className="mt-6 inline-block rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700">Ir para Minhas máquinas</Link>
      </Card>
    );
  }

  return (
    <Card className="mx-auto max-w-lg space-y-5 p-6">
      <div className="flex items-center gap-3">
        <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-blue-50 text-blue-700"><Plug className="h-5 w-5" /></div>
        <p className="text-sm text-slate-600">Só confirme um código que você mesmo gerou no app do conector.</p>
      </div>
      <Field label="Código do conector">
        <input value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} placeholder="ABCD-EFGH" className={`${inputClass} text-center font-mono text-2xl tracking-widest`} />
      </Field>
      <Field label="Nome deste conector" hint="Ajuda a identificar quando você tiver mais de uma oficina.">
        <input value={name} onChange={(e) => setName(e.target.value)} className={inputClass} />
      </Field>
      <Button className="w-full" onClick={confirm} disabled={busy || code.replace(/[^A-Z0-9]/gi, "").length < 8}>
        {busy ? "Confirmando…" : "Confirmar e conectar"}
      </Button>
      <ErrorBox message={error} />
    </Card>
  );
}
