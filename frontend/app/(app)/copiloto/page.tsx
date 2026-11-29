"use client";

import { AlertTriangle, ArrowRight, CheckCircle2, MapPin, Sparkles } from "lucide-react";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { Button, Card, ErrorBox, inputClass, MachineBadge, PageHeader } from "@/components/ui";
import { useApi, type CopilotAnswer, type CopilotNeed } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";

const EXAMPLES = [
  "Preciso imprimir uma peça de 15 x 8 x 4 cm em PETG em São Paulo",
  "Suporte de 120x40x30 mm em ABS até sexta",
  "3 peças de 20 x 20 x 20 mm em PLA para amanhã",
];

export default function CopilotPage() {
  const api = useApi();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [answer, setAnswer] = useState<CopilotAnswer | null>(null);

  async function ask(value: string) {
    if (value.trim().length < 3) return;
    setBusy(true);
    setError(null);
    try {
      setAnswer(await api<CopilotAnswer>("/copilot", { method: "POST", body: JSON.stringify({ text: value.trim() }) }));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    void ask(text);
  }

  return (
    <>
      <PageHeader
        title="Copiloto de engenharia"
        subtitle="Descreva a peça como falaria com um colega: medidas, material, cidade e prazo. O copiloto mostra as máquinas publicadas que servem e o primeiro horário livre."
      />

      <Card className="p-4">
        <form onSubmit={submit} className="flex flex-col gap-3 sm:flex-row">
          <input
            value={text}
            onChange={(e) => setText(e.target.value)}
            maxLength={500}
            placeholder="Ex.: preciso de uma peça de 15 x 8 x 4 cm em PETG em Campinas até sexta"
            className={`${inputClass} flex-1`}
            aria-label="Pedido"
          />
          <Button type="submit" disabled={busy || text.trim().length < 3}>
            <Sparkles className="h-4 w-4" /> {busy ? "Procurando…" : "Encontrar máquinas"}
          </Button>
        </form>
        <div className="mt-3 flex flex-wrap gap-2">
          {EXAMPLES.map((ex) => (
            <button
              key={ex}
              type="button"
              disabled={busy}
              onClick={() => { setText(ex); void ask(ex); }}
              className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs text-slate-700 hover:border-blue-300 hover:bg-blue-50"
            >
              {ex}
            </button>
          ))}
        </div>
        <p className="mt-3 text-xs text-slate-500">
          O texto é enviado a um modelo de IA (Groq) só para extrair medidas, material, lugar e prazo. Não escreva dados
          pessoais nem segredos do projeto. As máquinas, os preços e os links vêm sempre do marketplace, nunca do modelo.
        </p>
      </Card>

      <ErrorBox message={error} />

      {answer && (
        <div className="mt-6 space-y-4">
          <Card className="p-4">
            <div className="text-sm font-semibold text-slate-900">{answer.message}</div>
            <NeedChips need={answer.need} />
            <div className="mt-2 text-xs text-slate-500">
              Pedido entendido {answer.understood_by === "ia" ? "pelo modelo de IA" : "por regras fixas (modelo indisponível)"}.
              Confira as medidas antes de reservar: na página da máquina, o envio do G-code mostra se a peça cabe de verdade.
            </div>
          </Card>

          {answer.matches.map((m, i) => (
            <Card key={m.printer.printer_id} className="p-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-xs text-slate-400">#{i + 1}</span>
                    <span className="font-display text-base font-semibold text-slate-900">{m.printer.name}</span>
                    <MachineBadge online={m.printer.online} state={m.printer.state} />
                  </div>
                  <div className="mt-1 flex items-center gap-1.5 text-xs text-slate-500">
                    <MapPin className="h-3.5 w-3.5" /> {m.printer.region.city} · {m.printer.region.state}
                    {m.printer.model && <> · {m.printer.model}</>}
                  </div>
                </div>
                <div className="text-right">
                  <span className="font-mono text-xl font-semibold tabular-nums text-slate-900">{m.printer.price_per_hour}</span>
                  <span className="ml-1 text-xs text-slate-500">créditos / hora</span>
                </div>
              </div>
              <ul className="mt-3 space-y-1 text-sm text-slate-700">
                {m.reasons.map((r) => (
                  <li key={r} className="flex items-start gap-1.5"><CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" /> {r}</li>
                ))}
                {m.warnings.map((w) => (
                  <li key={w} className="flex items-start gap-1.5 text-amber-800"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" /> {w}</li>
                ))}
              </ul>
              <div className="mt-3 flex items-center justify-between">
                <span className="text-xs text-slate-500">{m.next_slot && `Primeiro horário: ${fmtDateTime(m.next_slot.start)}`}</span>
                <Link href={`/marketplace/maquina?id=${m.printer.printer_id}`} className="inline-flex items-center gap-1 text-sm font-semibold text-blue-700 hover:underline">
                  Ver e reservar <ArrowRight className="h-4 w-4" />
                </Link>
              </div>
            </Card>
          ))}

          {answer.excluded.length > 0 && (
            <Card className="p-4 text-sm text-slate-600">
              <div className="mb-1 font-semibold text-slate-900">Ficaram de fora</div>
              <ul className="list-disc pl-5">{answer.excluded.map((x) => <li key={x}>{x}</li>)}</ul>
            </Card>
          )}
        </div>
      )}
    </>
  );
}

function NeedChips({ need }: { need: CopilotNeed }) {
  const chips: string[] = [];
  if (need.x_mm && need.y_mm && need.z_mm) chips.push(`${need.x_mm} × ${need.y_mm} × ${need.z_mm} mm`);
  if (need.material) chips.push(need.material);
  if (need.quantity) chips.push(`${need.quantity} ${need.quantity === 1 ? "peça" : "peças"}`);
  if (need.city || need.state) chips.push([need.city, need.state].filter(Boolean).join(" · "));
  if (need.deadline) chips.push(`até ${need.deadline.split("-").reverse().slice(0, 2).join("/")}`);
  if (chips.length === 0) return null;
  return (
    <div className="mt-2 flex flex-wrap gap-1.5">
      {chips.map((c) => <span key={c} className="rounded-md bg-blue-50 px-2 py-0.5 font-mono text-xs text-blue-800">{c}</span>)}
    </div>
  );
}
