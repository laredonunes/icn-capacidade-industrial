"use client";

import { Show, SignInButton, UserButton } from "@clerk/react";
import { Building2, CalendarClock, Cpu, Layers, Menu, Sparkles, Store, Wallet, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, type ReactNode } from "react";
import { useResource, type WalletView } from "@/lib/api";
import { credits } from "@/lib/format";

const NAV = [
  { section: "Consumidor", items: [
    { href: "/copiloto", label: "Copiloto de engenharia", Icon: Sparkles },
    { href: "/marketplace", label: "Marketplace", Icon: Store },
    { href: "/reservas", label: "Minhas reservas", Icon: CalendarClock },
    { href: "/carteira", label: "Carteira de créditos", Icon: Wallet },
  ] },
  { section: "Fornecedor", items: [
    { href: "/fornecedor", label: "Minhas máquinas", Icon: Cpu },
  ] },
  { section: "Conta", items: [
    { href: "/empresa", label: "Empresa e ERP", Icon: Building2 },
  ] },
];

const TITLES: [string, string][] = [
  ["/copiloto", "Consumidor / Copiloto de engenharia"],
  ["/marketplace", "Marketplace / Máquinas disponíveis"],
  ["/reservas", "Consumidor / Minhas reservas"],
  ["/carteira", "Consumidor / Carteira"],
  ["/fornecedor", "Fornecedor / Minhas máquinas"],
  ["/conectar", "Fornecedor / Conectar conector"],
  ["/recibos", "Prova de produção"],
  ["/empresa", "Conta / Empresa e ERP"],
];

function Balance() {
  const { data } = useResource<WalletView>("/wallet", 15_000);
  if (!data) return null;
  return (
    <Link href="/carteira" className="hidden items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 sm:inline-flex">
      <Wallet className="h-4 w-4 text-slate-500" />
      <span className="font-mono font-semibold tabular-nums text-blue-700">{credits(data.wallet.balance)}</span>
    </Link>
  );
}

function Sidebar({ onNavigate }: { onNavigate: () => void }) {
  const pathname = usePathname();
  return (
    <div className="flex h-full w-64 shrink-0 flex-col border-r border-slate-800 bg-slate-950 text-slate-300">
      <Link href="/" className="flex h-16 items-center gap-2.5 border-b border-slate-800/80 px-5">
        <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-blue-600">
          <Layers className="h-4 w-4 text-white" />
        </div>
        <span className="truncate font-display text-base font-bold tracking-tight text-white">ICN Capacidade</span>
      </Link>
      <nav className="flex-1 space-y-6 overflow-y-auto px-3 py-5">
        {NAV.map(({ section, items }) => (
          <div key={section}>
            <div className="px-3 pb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">{section}</div>
            <div className="space-y-1">
              {items.map(({ href, label, Icon }) => {
                const active = pathname === href || pathname.startsWith(`${href}/`);
                return (
                  <Link
                    key={href}
                    href={href}
                    onClick={onNavigate}
                    className={`flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
                      active ? "bg-blue-600 text-white" : "text-slate-300 hover:bg-slate-900 hover:text-white"
                    }`}
                  >
                    <Icon className="h-4 w-4 shrink-0" />
                    <span className="truncate">{label}</span>
                  </Link>
                );
              })}
            </div>
          </div>
        ))}
      </nav>
      <div className="border-t border-slate-800 p-4 text-xs leading-relaxed text-slate-500">
        Créditos de hora-máquina: comprados na carteira, bloqueados na reserva e pagos ao fornecedor só com recibo válido.
      </div>
    </div>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const title = TITLES.find(([prefix]) => pathname.startsWith(prefix))?.[1] ?? "ICN Capacidade Industrial";

  return (
    <div className="flex min-h-screen bg-slate-50">
      <aside className="sticky top-0 hidden h-screen lg:block">
        <Sidebar onNavigate={() => {}} />
      </aside>
      {open && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="fixed inset-0 bg-slate-950/60" onClick={() => setOpen(false)} />
          <div className="relative z-10 flex h-full">
            <Sidebar onNavigate={() => setOpen(false)} />
            <button type="button" onClick={() => setOpen(false)} className="m-3 flex h-9 w-9 items-center justify-center rounded-lg bg-slate-900 text-white" aria-label="Fechar menu">
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between gap-6 border-b border-slate-200 bg-white px-4 sm:px-8">
          <div className="flex min-w-0 items-center gap-3">
            <button type="button" onClick={() => setOpen(true)} className="rounded-lg p-2 text-slate-600 hover:bg-slate-100 lg:hidden" aria-label="Abrir navegação">
              <Menu className="h-5 w-5" />
            </button>
            <div className="truncate text-sm font-medium text-slate-600">{title}</div>
          </div>
          <div className="flex shrink-0 items-center gap-3">
            <Show when="signed-in">
              <Balance />
              <UserButton />
            </Show>
            <Show when="signed-out">
              <SignInButton mode="modal">
                <button type="button" className="rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-semibold text-white hover:bg-blue-700">Entrar</button>
              </SignInButton>
            </Show>
          </div>
        </header>
        <main className="mx-auto w-full max-w-7xl flex-1 space-y-6 px-4 py-8 sm:px-8">{children}</main>
      </div>
    </div>
  );
}

/** Mostra o conteúdo só com login; senão, um convite para entrar. */
export function RequireAuth({ children, reason }: { children: ReactNode; reason: string }) {
  return (
    <>
      <Show when="signed-in">{children}</Show>
      <Show when="signed-out">
        <div className="rounded-xl border border-slate-200 bg-white px-6 py-12 text-center">
          <p className="font-display text-base font-semibold text-slate-900">Entre na sua conta</p>
          <p className="mt-2 text-sm text-slate-600">{reason}</p>
          <div className="mt-5">
            <SignInButton mode="modal">
              <button type="button" className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700">Entrar ou criar conta</button>
            </SignInButton>
          </div>
        </div>
      </Show>
    </>
  );
}
