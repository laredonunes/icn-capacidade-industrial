import { Download, ExternalLink, FileCode2, FileText, ShieldCheck } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";
import { PublicFrame } from "@/components/PublicFrame";
import { Card, CardTitle, LinkButton, PageHeader } from "@/components/ui";
import { API_URL } from "@/lib/api";
import { withBase } from "@/lib/base";
import { DEMO_RECEIPTS, REPO_URL } from "@/lib/demo";

export const metadata = { title: "Como avaliar · ICN Capacidade Industrial" };

const FILES = [
  {
    href: "/exemplos/cubo.gcode",
    name: "cubo.gcode",
    Icon: FileCode2,
    text: "Cubo de 20 mm, 100 camadas. Envie na página da máquina para ver a análise (tempo, tamanho, se cabe na mesa) e reservar.",
  },
  {
    href: "/exemplos/nfse-invalida.xml",
    name: "nfse-invalida.xml",
    Icon: FileText,
    text: "NFS-e de homologação com CNPJs, valor e descrição errados. Enviada numa reserva que aguarda nota, é recusada e os motivos aparecem na tela.",
  },
];

function Step({ n, title, children }: { n: number; title: string; children: ReactNode }) {
  return (
    <li className="flex gap-4 px-5 py-4">
      <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-blue-600 font-mono text-xs font-semibold text-white">{n}</div>
      <div className="min-w-0">
        <div className="text-sm font-semibold text-slate-900">{title}</div>
        <div className="mt-1 text-sm leading-relaxed text-slate-600">{children}</div>
      </div>
    </li>
  );
}

export default function Page() {
  return (
    <PublicFrame>
      <PageHeader
        title="Como avaliar em 5 minutos"
        subtitle="Roteiro para jurados do Hack Brasil 2026 (trilha Logística & Automação): do pedido ao recibo de produção, sem instalar nada."
        aside={<LinkButton href="/entrar">Entrar</LinkButton>}
      />

      <div className="grid gap-6 lg:grid-cols-[1.5fr_1fr]">
        <Card>
          <CardTitle>Passo a passo</CardTitle>
          <ol className="divide-y divide-slate-100">
            <Step n={1} title="Entre">
              Crie uma conta na tela <Link href="/entrar" className="font-semibold text-blue-700 hover:underline">Entrar</Link>; leva um minuto. A
              mesma conta reserva e oferece máquinas.
            </Step>
            <Step n={2} title="Peça uma máquina ao Copiloto ou abra o Marketplace">
              Escreva, por exemplo, "peça de 12 × 9 × 2,5 cm em PLA". A IA só extrai medidas, material, lugar e prazo; as máquinas vêm da busca
              da plataforma, entre as publicadas.
            </Step>
            <Step n={3} title="Envie o G-code e reserve">
              Na página da máquina simulada, envie o <code className="font-mono text-xs">cubo.gcode</code> (ao lado). A plataforma lê o arquivo e
              sugere os blocos de 30 minutos. A reserva bloqueia créditos de hora-máquina; se faltar saldo, a compra na <em>Carteira</em> é
              simulada nesta versão.
            </Step>
            <Step n={4} title="Acompanhe a execução e abra o recibo">
              No horário reservado, o ICN Conector baixa o arquivo, confere o SHA-256 e executa. Em <em>Minhas reservas</em>, o link do recibo
              mostra os hashes do arquivo e da telemetria. Um recibo válido libera o pagamento ao fornecedor; falha ou recibo inválido devolvem os
              créditos.
            </Step>
            <Step n={5} title="Para empresas: conferência da NFS-e">
              Com CNPJ e "liberar o pagamento só com a NFS-e" marcados em <em>Empresa e ERP</em>, a reserva fica <em>Aguardando nota fiscal</em>.
              O fornecedor baixa a NFS-e de exemplo da própria reserva (válida) e a envia; para ver uma recusa, envie a{" "}
              <code className="font-mono text-xs">nfse-invalida.xml</code>.
            </Step>
          </ol>
        </Card>

        <div className="space-y-6">
          <Card>
            <CardTitle>Arquivos de exemplo</CardTitle>
            <ul className="divide-y divide-slate-100">
              {FILES.map(({ href, name, Icon, text }) => (
                <li key={name} className="px-5 py-4">
                  <a href={withBase(href)} download={name} className="inline-flex items-center gap-2 font-mono text-sm font-semibold text-blue-700 hover:underline">
                    <Icon className="h-4 w-4" /> {name} <Download className="h-3.5 w-3.5" />
                  </a>
                  <p className="mt-1 text-xs leading-relaxed text-slate-600">{text}</p>
                </li>
              ))}
            </ul>
          </Card>

          <Card>
            <CardTitle>Recibos públicos (sem login)</CardTitle>
            <ul className="divide-y divide-slate-100">
              {DEMO_RECEIPTS.map((id) => (
                <li key={id} className="px-5 py-3">
                  <Link href={`/recibo?id=${id}`} className="inline-flex items-center gap-2 text-sm font-semibold text-blue-700 hover:underline">
                    <ShieldCheck className="h-4 w-4" /> <span className="font-mono">{id.slice(0, 12)}…</span>
                  </Link>
                </li>
              ))}
            </ul>
          </Card>

          <Card>
            <CardTitle>Links</CardTitle>
            <ul className="space-y-2 px-5 py-4 text-sm">
              {[
                [REPO_URL, "Código-fonte (MIT)"],
                [`${REPO_URL}/releases/latest`, "ICN Conector para Windows e Linux"],
                [`${API_URL}/health`, "API no ar (health)"],
              ].map(([href, label]) => (
                <li key={href}>
                  <a href={href} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 font-semibold text-blue-700 hover:underline">
                    {label} <ExternalLink className="h-3.5 w-3.5" />
                  </a>
                </li>
              ))}
              <li>
                <Link href="/integracao-erp" className="font-semibold text-blue-700 hover:underline">Integração com ERP (API e webhooks)</Link>
              </li>
            </ul>
          </Card>
        </div>
      </div>

      <p className="rounded-lg border border-slate-200 bg-white px-5 py-4 text-xs leading-relaxed text-slate-600">
        <strong className="text-slate-900">Sobre os créditos:</strong> são unidades pré-pagas de reserva operacional de hora-máquina. Servem só
        para reservar horários nas máquinas da plataforma: não são criptoativo, não rendem e não podem ser negociados ou revendidos.
      </p>
    </PublicFrame>
  );
}
