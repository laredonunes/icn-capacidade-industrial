import type { NextConfig } from "next";

// Site estático (GitHub Pages). Todas as páginas rodam no navegador e falam com a
// API pelo NEXT_PUBLIC_API_URL; o login do Clerk também é só no navegador.
const basePath = (process.env.NEXT_PUBLIC_BASE_PATH ?? "").replace(/\/$/, "");

const config: NextConfig = {
  reactStrictMode: true,
  output: "export",
  trailingSlash: true, // /marketplace/ -> marketplace/index.html
  images: { unoptimized: true },
  ...(basePath ? { basePath } : {}),
};

export default config;
