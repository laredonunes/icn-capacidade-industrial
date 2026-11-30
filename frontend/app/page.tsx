import { ArrowRight, CalendarClock, Cpu, Download, Layers, ReceiptText, ShieldCheck, Store, Wallet } from "lucide-react";
import Link from "next/link";
import { FaqChat } from "@/components/FaqChat";

const STEPS_CONSUMER = [
  { Icon: Store, title: "Escolha a máquina", text: "Filtre por cidade, material, tipo e preço por hora." },
  { Icon: Wallet, title: "Reserve com créditos", text: "Os créditos ficam bloqueados até a peça ser produzida." },
  { Icon: ReceiptText, title: "Receba a prova", text: "O conector gera um recibo assinado com a telemetria do trabalho." },
];

const STEPS_PROVIDER = [
  { Icon: Download, title: "Instale o conector", text: "Windows ou Linux. Funciona atrás do roteador, sem abrir portas." },
  { Icon: Cpu, title: "Ligue suas máquinas", text: "Klipper/Moonraker, OctoPrint ou Creality K1. Várias por conector." },
  { Icon: CalendarClock, title: "Publique a agenda", text: "Defina preço, região e horários. As reservas chegam sozinhas." },
];

export default function Home() {
  return (
    <div className="min-h-screen bg-slate-50">
      <section className="bg-slate-950 text-white">
        <div className="mx-auto max-w-6xl px-6 py-6">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-600">
                <Layers className="h-4 w-4 text-white" />
              </div>
              <span className="font-display text-lg font-bold tracking-tight">ICN Capacidade Industrial</span>
            </div>
            <nav className="flex items-center gap-2 text-sm">
              <Link href="/marketplace" className="rounded-lg px-3 py-2 text-slate-300 hover:text-white">Marketplace</Link>
              <Link href="/fornecedor" className="rounded-lg px-3 py-2 text-slate-300 hover:text-white">Sou fornecedor</Link>
              <Link href="/integracao-erp" className="hidden rounded-lg px-3 py-2 text-slate-300 hover:text-white sm:inline">Integração com ERP</Link>
              <Link href="/demo" className="hidden rounded-lg px-3 py-2 text-slate-300 hover:text-white sm:inline">Como avaliar</Link>
              <Link href="/entrar" className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 font-semibold hover:bg-slate-800">Entrar</Link>
            </nav>
          </div>

          <div className="grid gap-8 py-16 lg:grid-cols-[1.2fr_1fr_1fr] lg:py-24">
            <div>
              <h1 className="max-w-2xl font-display text-4xl font-bold leading-tight tracking-tight lg:text-5xl">
                Horas ociosas de impressoras 3D e CNCs, reservadas como um delivery.
              </h1>
              <p className="mt-5 max-w-xl text-base leading-relaxed text-slate-300">
                Quem tem máquina parada publica a agenda. Quem precisa produzir reserva o horário, envia o arquivo e paga com
                créditos. O pagamento só é liberado quando a máquina comprova que produziu.
              </p>
              <div className="mt-8 flex flex-wrap gap-3">
                <Link href="/marketplace" className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-5 py-3 text-sm font-semibold hover:bg-blue-700">
                  Ver máquinas disponíveis <ArrowRight className="h-4 w-4" />
                </Link>
                <Link href="/fornecedor" className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-900 px-5 py-3 text-sm font-semibold hover:bg-slate-800">
                  Oferecer minhas máquinas
                </Link>
                <Link href="/demo" className="inline-flex items-center gap-2 rounded-lg px-3 py-3 text-sm font-semibold text-blue-300 hover:text-white">
                  Sou jurado: como avaliar
                </Link>
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-6">
              <div className="flex items-center gap-2 text-sm font-semibold text-white">
                <ShieldCheck className="h-4 w-4 text-blue-400" /> Prova de produção
              </div>
              <pre className="mt-4 overflow-x-auto rounded-lg bg-slate-950 p-4 font-mono text-xs leading-relaxed text-slate-300">
{`{
  "file_name": "suporte.gcode",
  "file_sha256": "9f2c…a41e",
  "outcome": "completed",
  "duration_s": 5400,
  "telemetry_samples": 2700,
  "receipt_sha256": "c07d…3b9a"
}`}
              </pre>
              <p className="mt-4 text-xs leading-relaxed text-slate-400">
                O conector assina o recibo ao fim de cada trabalho. A plataforma confere o arquivo, o horário e o resultado
                antes de pagar o fornecedor. Se algo não confere, os créditos voltam para quem reservou.
              </p>
            </div>
            <FaqChat />
          </div>
        </div>
      </section>

      <section className="mx-auto grid max-w-6xl gap-10 px-6 py-16 lg:grid-cols-2">
        {[
          { title: "Para quem precisa produzir", steps: STEPS_CONSUMER },
          { title: "Para quem tem máquina parada", steps: STEPS_PROVIDER },
        ].map(({ title, steps }) => (
          <div key={title}>
            <h2 className="font-display text-xl font-bold text-slate-900">{title}</h2>
            <ol className="mt-6 space-y-4">
              {steps.map(({ Icon, title: stepTitle, text }, i) => (
                <li key={stepTitle} className="flex gap-4 rounded-xl border border-slate-200 bg-white p-4">
                  <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-blue-50 text-blue-700">
                    <Icon className="h-4 w-4" />
                  </div>
                  <div>
                    <div className="text-sm font-semibold text-slate-900">
                      <span className="mr-2 font-mono text-slate-400">{i + 1}.</span>
                      {stepTitle}
                    </div>
                    <p className="mt-1 text-sm text-slate-600">{text}</p>
                  </div>
                </li>
              ))}
            </ol>
          </div>
        ))}
      </section>

      <footer className="border-t border-slate-200 py-8 text-center text-xs text-slate-500">
        ICN Capacidade Industrial · Hack Brasil 2026 · créditos de hora-máquina, sem valor de investimento
      </footer>
    </div>
  );
}
