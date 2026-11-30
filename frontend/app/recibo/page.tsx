"use client";

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { PublicFrame } from "@/components/PublicFrame";
import { ReceiptView } from "@/components/ReceiptView";
import { Loading, PageHeader } from "@/components/ui";

/** Recibo público: /recibo/?id=<código da reserva>. Abre sem login. */
export default function Page() {
  return (
    <PublicFrame>
      <PageHeader
        title="Prova de produção"
        subtitle="Recibo emitido pelo conector ao fim do trabalho e conferido pela plataforma. Esta página é pública: qualquer pessoa com o link pode conferir."
      />
      <Suspense fallback={<Loading />}>
        <Receipt />
      </Suspense>
    </PublicFrame>
  );
}

function Receipt() {
  return <ReceiptView id={useSearchParams().get("id") ?? ""} />;
}
