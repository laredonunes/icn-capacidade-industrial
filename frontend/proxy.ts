import { clerkMiddleware } from "@clerk/nextjs/server";

// Só disponibiliza a sessão do Clerk. Cada página decide o que exige login,
// e a API confere o token de novo.
export default clerkMiddleware();

export const config = {
  matcher: [
    "/((?!_next|[^?]*\\.(?:html?|css|js(?!on)|jpe?g|webp|png|gif|svg|ttf|woff2?|ico|csv|docx?|xlsx?|zip|webmanifest)).*)",
    "/(api|trpc)(.*)",
  ],
};
