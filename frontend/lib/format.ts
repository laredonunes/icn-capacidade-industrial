const TZ = "America/Sao_Paulo";

export const WEEKDAYS = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"];

export function fmtTime(iso: string): string {
  return new Intl.DateTimeFormat("pt-BR", { timeZone: TZ, hour: "2-digit", minute: "2-digit" }).format(new Date(iso));
}

export function fmtDateTime(iso: string): string {
  return new Intl.DateTimeFormat("pt-BR", {
    timeZone: TZ,
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(iso));
}

export function fmtRange(start: string, end: string): string {
  return `${fmtDateTime(start)} – ${fmtTime(end)}`;
}

/** Data de hoje em São Paulo, AAAA-MM-DD. */
export function todaySP(offsetDays = 0): string {
  const d = new Date(Date.now() + offsetDays * 86_400_000);
  return new Intl.DateTimeFormat("en-CA", { timeZone: TZ }).format(d);
}

export function hours(start: string, end: string): number {
  return (new Date(end).getTime() - new Date(start).getTime()) / 3_600_000;
}

export function credits(n: number): string {
  return `${n.toLocaleString("pt-BR")} ${Math.abs(n) === 1 ? "crédito" : "créditos"}`;
}

export function shortHash(hash: string | null | undefined, size = 12): string {
  return hash ? `${hash.slice(0, size)}…` : "—";
}
