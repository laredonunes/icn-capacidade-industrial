"use client";

import { SignIn } from "@clerk/react";
import { AuthFrame } from "@/components/AuthFrame";
import { withBase } from "@/lib/base";

export default function Page() {
  return (
    <AuthFrame>
      <SignIn routing="hash" fallbackRedirectUrl={withBase("/marketplace/")} signUpUrl={withBase("/cadastro/")} />
    </AuthFrame>
  );
}
