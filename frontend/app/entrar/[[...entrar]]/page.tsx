import { SignIn } from "@clerk/nextjs";
import { AuthFrame } from "@/components/AuthFrame";

export default function Page() {
  return (
    <AuthFrame>
      <SignIn fallbackRedirectUrl="/marketplace" signUpUrl="/cadastro" />
    </AuthFrame>
  );
}
