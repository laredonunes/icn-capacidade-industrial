import { Layers } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

export function AuthFrame({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col bg-slate-50 lg:flex-row">
      <div className="flex flex-col justify-between border-b border-slate-800 bg-slate-950 p-8 text-white lg:w-[46%] lg:border-r lg:border-b-0 lg:p-14">
        <Link href="/" className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-600">
            <Layers className="h-4 w-4 text-white" />
          </div>
          <span className="font-display text-lg font-bold tracking-tight">ICN Capacidade Industrial</span>
        </Link>
        <div className="mt-10 max-w-md">
          <h1 className="font-display text-3xl font-bold leading-tight tracking-tight">Uma conta para reservar e para oferecer máquinas.</h1>
          <p className="mt-4 text-sm leading-relaxed text-slate-300">
            Compre créditos e reserve horas de impressão 3D ou CNC. Ou instale o conector e coloque suas máquinas ociosas no marketplace.
          </p>
        </div>
        <div className="mt-10 text-xs text-slate-500">
          Hack Brasil 2026 · <Link href="/demo" className="underline hover:text-slate-300">como avaliar</Link>
        </div>
      </div>
      <div className="flex flex-1 items-center justify-center p-8">{children}</div>
    </div>
  );
}
