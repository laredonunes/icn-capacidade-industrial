import { SignUp } from "@clerk/nextjs";
import { AuthFrame } from "@/components/AuthFrame";

export default function Page() {
  return (
    <AuthFrame>
      <SignUp fallbackRedirectUrl="/marketplace" signInUrl="/entrar" />
    </AuthFrame>
  );
}
