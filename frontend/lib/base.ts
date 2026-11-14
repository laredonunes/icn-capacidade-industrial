/** Prefixo do site quando publicado num subcaminho (GitHub Pages: /icn-capacidade-industrial). */
export const BASE_PATH = (process.env.NEXT_PUBLIC_BASE_PATH ?? "").replace(/\/$/, "");

/** Caminho com o prefixo, para quem não passa pelo <Link> do Next (Clerk, links externos). */
export function withBase(path: string): string {
  return `${BASE_PATH}${path}`;
}
