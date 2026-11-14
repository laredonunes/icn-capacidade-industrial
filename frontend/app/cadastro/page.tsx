"use client";

import { SignUp } from "@clerk/react";
import { AuthFrame } from "@/components/AuthFrame";
import { withBase } from "@/lib/base";

export default function Page() {
  return (
    <AuthFrame>
      <SignUp routing="hash" fallbackRedirectUrl={withBase("/marketplace/")} signInUrl={withBase("/entrar/")} />
    </AuthFrame>
  );
}
