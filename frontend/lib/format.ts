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

/** 9000 -> "2h30"; 7200 -> "2h"; 1200 -> "20 min" (igual ao backend). */
export function fmtDuration(seconds: number): string {
  const h = Math.floor(Math.round(seconds) / 3600);
  const m = Math.floor((Math.round(seconds) % 3600) / 60);
  if (h && m) return `${h}h${String(m).padStart(2, "0")}`;
  return h ? `${h}h` : `${Math.max(m, 1)} min`;
}

/** 'PrusaSlicer 2.7.1 on …' -> 'PrusaSlicer'; 'Cura_SteamEngine 5.6' -> 'Cura' (igual ao backend). */
export function slicerName(slicer: string): string {
  const name = slicer.split(/\s+/)[0];
  return name.toLowerCase().startsWith("cura") ? "Cura" : name;
}

/** 11222333000181 → 11.222.333/0001-81 */
export function fmtCnpj(cnpj: string | null | undefined): string {
  const d = (cnpj ?? "").replace(/\D/g, "");
  if (d.length !== 14) return cnpj || "—";
  return `${d.slice(0, 2)}.${d.slice(2, 5)}.${d.slice(5, 8)}/${d.slice(8, 12)}-${d.slice(12)}`;
}

export function fmtBrl(value: string | null | undefined): string {
  if (!value) return "—";
  return Number(value).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
}
