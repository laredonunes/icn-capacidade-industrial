"use client";

import { ClerkProvider } from "@clerk/react";
import { ptBR } from "@clerk/localizations";
import { useRouter } from "next/navigation";
import type { ReactNode } from "react";
import { BASE_PATH, withBase } from "@/lib/base";

const PUBLISHABLE_KEY = process.env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY ?? "";

/** Clerk só no navegador (site estático). A navegação do Clerk usa o roteador do Next. */
export function ClerkClient({ children }: { children: ReactNode }) {
  const router = useRouter();
  // o Clerk passa caminhos com o prefixo do site; o roteador do Next já o acrescenta
  const strip = (to: string) => (BASE_PATH && to.startsWith(BASE_PATH) ? to.slice(BASE_PATH.length) || "/" : to);
  return (
    <ClerkProvider
      publishableKey={PUBLISHABLE_KEY}
      localization={ptBR}
      signInUrl={withBase("/entrar/")}
      signUpUrl={withBase("/cadastro/")}
      afterSignOutUrl={withBase("/")}
      routerPush={(to) => router.push(strip(to))}
      routerReplace={(to) => router.replace(strip(to))}
    >
      {children}
    </ClerkProvider>
  );
}
