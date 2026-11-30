"use client";

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { ReceiptView } from "@/components/ReceiptView";
import { Loading, PageHeader } from "@/components/ui";

export default function Page() {
  return (
    <Suspense fallback={<Loading />}>
      <ReceiptPage />
    </Suspense>
  );
}

function ReceiptPage() {
  const id = useSearchParams().get("id") ?? "";
  return (
    <>
      <PageHeader title="Prova de produção" subtitle="Recibo emitido pelo conector ao fim do trabalho e conferido pela plataforma." />
      <ReceiptView id={id} />
    </>
  );
}
