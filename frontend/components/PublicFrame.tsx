import { Layers } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

/** Moldura das páginas abertas, sem login (recibo público, roteiro de avaliação). */
export function PublicFrame({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col bg-slate-50">
      <header className="bg-slate-950 text-white">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-6 py-5">
          <Link href="/" className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-600">
              <Layers className="h-4 w-4 text-white" />
            </div>
            <span className="font-display text-lg font-bold tracking-tight">ICN Capacidade Industrial</span>
          </Link>
          <nav className="flex items-center gap-2 text-sm">
            <Link href="/demo" className="rounded-lg px-3 py-2 text-slate-300 hover:text-white">Como avaliar</Link>
            <Link href="/entrar" className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 font-semibold hover:bg-slate-800">Entrar</Link>
          </nav>
        </div>
      </header>
      <main className="mx-auto w-full max-w-5xl flex-1 space-y-6 px-6 py-10">{children}</main>
      <footer className="border-t border-slate-200 py-8 text-center text-xs text-slate-500">
        ICN Capacidade Industrial · Hack Brasil 2026 · créditos de hora-máquina, sem valor de investimento
      </footer>
    </div>
  );
}
