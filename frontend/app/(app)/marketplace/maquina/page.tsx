"use client";

import { Show, SignInButton } from "@clerk/react";
import { ArrowLeft, FileUp, MapPin } from "lucide-react";
import Link from "next/link";
import { useSearchParams, useRouter } from "next/navigation";
import { Suspense, useMemo, useState } from "react";
import { Button, Card, CardTitle, ErrorBox, Loading, MachineBadge } from "@/components/ui";
import {
  uploadToUrl,
  useApi,
  useResource,
  type PublicPrinter,
  type ReservationCreated,
  type Slot,
  type WalletView,
} from "@/lib/api";
import { credits, fmtTime, todaySP, WEEKDAYS } from "@/lib/format";

export default function Page() {
  return (
    <Suspense fallback={<Loading />}>
      <PrinterPage />
    </Suspense>
  );
}

function PrinterPage() {
  const id = useSearchParams().get("id") ?? "";
  const { data: printer, error } = useResource<PublicPrinter>(`/marketplace/printers/${id}`, 30_000);

  if (error) return <ErrorBox message={error} />;
  if (!printer) return <Loading />;

  return (
    <>
      <Link href="/marketplace" className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900">
        <ArrowLeft className="h-4 w-4" /> Voltar ao marketplace
      </Link>
      <div className="grid gap-6 lg:grid-cols-[1fr_1.4fr]">
        <Details printer={printer} />
        <Booking printer={printer} />
      </div>
    </>
  );
}

function Details({ printer: p }: { printer: PublicPrinter }) {
  return (
    <Card className="h-fit">
      <div className="space-y-4 p-5">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h1 className="font-display text-2xl font-bold text-slate-900">{p.name}</h1>
            <p className="text-sm text-slate-500">{p.model || (p.kind === "cnc" ? "CNC" : "Impressora 3D")}</p>
          </div>
          <MachineBadge online={p.online} state={p.state} />
        </div>
        <div className="flex items-center gap-1.5 text-sm text-slate-600">
          <MapPin className="h-4 w-4 text-slate-400" /> {p.region.city} · {p.region.state}
        </div>
        <div>
          <span className="font-mono text-3xl font-semibold tabular-nums text-slate-900">{p.price_per_hour}</span>
          <span className="ml-1.5 text-sm text-slate-500">créditos por hora</span>
        </div>
        {p.description && <p className="text-sm leading-relaxed text-slate-700">{p.description}</p>}
      </div>
      <dl className="grid grid-cols-2 gap-4 border-t border-slate-100 p-5 text-sm">
        <div>
          <dt className="text-xs text-slate-500">Materiais</dt>
          <dd className="mt-0.5 font-medium text-slate-900">{p.materials.join(", ") || "—"}</dd>
        </div>
        <div>
          <dt className="text-xs text-slate-500">Volume útil</dt>
          <dd className="mt-0.5 font-mono text-slate-900">
            {p.build_volume ? `${p.build_volume.x_mm}×${p.build_volume.y_mm}×${p.build_volume.z_mm} mm` : "—"}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-slate-500">Bico</dt>
          <dd className="mt-0.5 font-mono text-slate-900">{p.nozzle_mm ? `${p.nozzle_mm} mm` : "—"}</dd>
        </div>
      </dl>
      <div className="border-t border-slate-100 p-5">
        <div className="text-xs font-semibold text-slate-700">Horário de atendimento</div>
        <ul className="mt-2 space-y-1 text-sm">
          {WEEKDAYS.map((day, i) => {
            const windows = p.availability.filter((w) => w.weekday === i);
            return (
              <li key={day} className="flex justify-between">
                <span className="text-slate-600">{day}</span>
                <span className="font-mono text-slate-900">
                  {windows.length ? windows.map((w) => `${w.start}–${w.end}`).join(", ") : <span className="text-slate-400">fechado</span>}
                </span>
              </li>
            );
          })}
        </ul>
      </div>
    </Card>
  );
}

function dayLabel(iso: string, i: number): string {
  if (i === 0) return "Hoje";
  if (i === 1) return "Amanhã";
  const [y, m, d] = iso.split("-").map(Number);
  const date = new Date(Date.UTC(y, m - 1, d, 12));
  return new Intl.DateTimeFormat("pt-BR", { weekday: "short", day: "2-digit", timeZone: "UTC" }).format(date);
}

function Booking({ printer }: { printer: PublicPrinter }) {
  const api = useApi();
  const router = useRouter();
  const days = useMemo(() => Array.from({ length: 7 }, (_, i) => todaySP(i)), []);
  const [day, setDay] = useState(days[0]);
  const [first, setFirst] = useState<number | null>(null);
  const [last, setLast] = useState<number | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { data: slots, loading } = useResource<Slot[]>(`/marketplace/printers/${printer.printer_id}/slots?day=${day}`);

  const selected = useMemo(() => {
    if (!slots || first === null) return null;
    const end = last ?? first;
    const [a, b] = [Math.min(first, end), Math.max(first, end)];
    for (let i = a; i < b; i++) {
      if (slots[i].end !== slots[i + 1].start) return null; // não contínuo
    }
    return { start: slots[a].start, end: slots[b].end, a, b };
  }, [slots, first, last]);
  const hoursSelected = selected ? (new Date(selected.end).getTime() - new Date(selected.start).getTime()) / 3_600_000 : 0;
  const cost = Math.ceil(hoursSelected * printer.price_per_hour);

  function pick(i: number) {
    setError(null);
    if (first === null || last !== null) {
      setFirst(i);
      setLast(null);
    } else {
      setLast(i);
    }
  }

  async function book() {
    if (!selected || !file) return;
    setError(null);
    try {
      setBusy("Reservando o horário…");
      const created = await api<ReservationCreated>("/reservations", {
        method: "POST",
        body: JSON.stringify({ printer_id: printer.printer_id, start: selected.start, end: selected.end, file_name: file.name.replace(/[\\/]/g, "_") }),
      });
      const rid = created.reservation.reservation_id;
      setBusy("Enviando o arquivo…");
      await uploadToUrl(created.upload_url, file);
      setBusy("Conferindo o arquivo…");
      try {
        await api(`/reservations/${rid}/submit`, { method: "POST" });
      } catch (err) {
        // arquivo recusado (não cabe na mesa, tempo maior que a reserva…): desfaz a reserva e devolve os créditos
        await api(`/reservations/${rid}/cancel`, { method: "POST" }).catch(() => undefined);
        throw new Error(`Arquivo recusado, reserva desfeita e créditos devolvidos: ${(err as Error).message}`);
      }
      router.push(`/reservas?nova=${rid}`);
    } catch (err) {
      setError((err as Error).message);
      setBusy(null);
    }
  }

  return (
    <Card>
      <CardTitle>Reservar horário</CardTitle>
      <div className="space-y-5 p-5">
        <div className="flex gap-2 overflow-x-auto pb-1">
          {days.map((d, i) => (
            <button
              key={d}
              type="button"
              onClick={() => { setDay(d); setFirst(null); setLast(null); }}
              className={`shrink-0 rounded-lg border px-3 py-2 text-sm font-medium capitalize ${
                d === day ? "border-blue-600 bg-blue-600 text-white" : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              {dayLabel(d, i)}
            </button>
          ))}
        </div>

        <div>
          <div className="mb-2 text-xs text-slate-500">Clique no horário de início e depois no último bloco. Cada bloco tem 30 minutos.</div>
          {loading && !slots ? (
            <Loading />
          ) : !slots?.length ? (
            <div className="rounded-lg border border-dashed border-slate-300 px-4 py-8 text-center text-sm text-slate-500">Sem horários livres neste dia.</div>
          ) : (
            <div className="grid grid-cols-4 gap-2 sm:grid-cols-6">
              {slots.map((s, i) => {
                const inRange = selected && i >= selected.a && i <= selected.b;
                return (
                  <button
                    key={s.start}
                    type="button"
                    onClick={() => pick(i)}
                    className={`rounded-lg border px-2 py-2 font-mono text-sm tabular-nums transition-colors ${
                      inRange ? "border-blue-600 bg-blue-600 text-white" : i === first ? "border-blue-600 bg-blue-50 text-blue-700" : "border-slate-200 bg-white text-slate-800 hover:border-blue-400"
                    }`}
                  >
                    {fmtTime(s.start)}
                  </button>
                );
              })}
            </div>
          )}
          {first !== null && last !== null && !selected && (
            <p className="mt-2 text-sm text-amber-700">Esse intervalo tem horários ocupados no meio. Escolha blocos seguidos.</p>
          )}
        </div>

        <label className="flex cursor-pointer items-center gap-3 rounded-lg border border-dashed border-slate-300 px-4 py-4 hover:border-blue-400">
          <FileUp className="h-5 w-5 text-slate-400" />
          <span className="text-sm text-slate-700">{file ? <><span className="font-semibold">{file.name}</span> · {(file.size / 1024).toFixed(0)} KB</> : "Escolher o arquivo G-code (já fatiado para esta máquina)"}</span>
          <input type="file" accept=".gcode,.gco,.g,.nc,.ngc,.tap" className="hidden" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </label>

        <div className="flex flex-col gap-4 rounded-lg bg-slate-50 p-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="text-sm text-slate-700">
            {selected ? (
              <>
                <span className="font-mono font-semibold">{fmtTime(selected.start)}–{fmtTime(selected.end)}</span> ·{" "}
                {hoursSelected.toLocaleString("pt-BR")} h ·{" "}
                <span className="font-mono font-semibold text-blue-700">{credits(cost)}</span>
                <Show when="signed-in"><WalletHint cost={cost} /></Show>
              </>
            ) : (
              "Escolha um horário."
            )}
          </div>
          <Show when="signed-in">
            <Button onClick={book} disabled={!selected || !file || busy !== null}>{busy ?? "Reservar"}</Button>
          </Show>
          <Show when="signed-out">
            <SignInButton mode="modal">
              <Button>Entrar para reservar</Button>
            </SignInButton>
          </Show>
        </div>
        <ErrorBox message={error} />
      </div>
    </Card>
  );
}

function WalletHint({ cost }: { cost: number }) {
  const { data } = useResource<WalletView>("/wallet");
  if (!data) return null;
  if (data.wallet.balance >= cost) return <span className="ml-2 text-xs text-slate-500">(saldo {data.wallet.balance})</span>;
  return (
    <span className="ml-2 text-xs text-amber-700">
      saldo insuficiente ({data.wallet.balance}). <Link href="/carteira" className="font-semibold underline">Comprar créditos</Link>
    </span>
  );
}
