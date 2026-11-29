"use client";

import { BookOpen } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { inputClass } from "@/components/ui";
import { useApi, useResource, type PrinterModelSpec } from "@/lib/api";

const fmtMm = (n: number) => n.toLocaleString("pt-BR");

/** Campo "Modelo" com busca no catálogo. Escolher um modelo chama `onPick` com
 *  as especificações; digitar texto livre desliga o vínculo com o catálogo. */
export function ModelPicker({
  value,
  modelId,
  onText,
  onPick,
}: {
  value: string;
  modelId: string | null;
  onText: (text: string) => void;
  onPick: (spec: PrinterModelSpec) => void;
}) {
  const api = useApi();
  const [results, setResults] = useState<PrinterModelSpec[]>([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const typed = useRef(false);
  const { data: spec } = useResource<PrinterModelSpec>(modelId ? `/printer-models/${modelId}` : null);

  useEffect(() => {
    if (!typed.current || value.trim().length < 2) {
      setResults([]);
      return;
    }
    const id = setTimeout(() => {
      api<PrinterModelSpec[]>(`/printer-models?q=${encodeURIComponent(value)}&limit=8`)
        .then((r) => {
          setResults(r);
          setActive(0);
          setOpen(true);
        })
        .catch(() => setResults([]));
    }, 200);
    return () => clearTimeout(id);
  }, [api, value]);

  function pick(s: PrinterModelSpec) {
    typed.current = false;
    setOpen(false);
    onPick(s);
  }

  return (
    <div className="block">
      <span className="text-xs font-semibold text-slate-700">Modelo</span>
      <div className="relative mt-1">
        <input
          value={value}
          onChange={(e) => {
            typed.current = true;
            onText(e.target.value);
          }}
          onFocus={() => results.length && setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 150)}
          onKeyDown={(e) => {
            if (!open || !results.length) return;
            if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => (a + 1) % results.length); }
            else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => (a - 1 + results.length) % results.length); }
            else if (e.key === "Enter") { e.preventDefault(); pick(results[active]); }
            else if (e.key === "Escape") setOpen(false);
          }}
          placeholder="Busque: K1, Ender-3, MK4…"
          autoComplete="off"
          role="combobox"
          aria-expanded={open}
          className={inputClass}
        />
        {open && results.length > 0 && (
          <ul role="listbox" className="absolute z-20 mt-1 max-h-72 w-full overflow-auto rounded-lg border border-slate-200 bg-white py-1 shadow-lg">
            {results.map((r, i) => (
              <li key={r.model_id} role="option" aria-selected={i === active}>
                <button
                  type="button"
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => pick(r)}
                  onMouseEnter={() => setActive(i)}
                  className={`flex w-full items-baseline justify-between gap-3 px-3 py-2 text-left text-sm ${i === active ? "bg-blue-50" : ""}`}
                >
                  <span className="text-slate-900">{r.name}</span>
                  <span className="shrink-0 font-mono text-xs text-slate-500">
                    {r.build_volume.x_mm}×{r.build_volume.y_mm}×{r.build_volume.z_mm}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      {modelId && spec ? (
        <span className="mt-1 flex items-start gap-1 text-xs text-slate-500">
          <BookOpen className="mt-px h-3.5 w-3.5 shrink-0" />
          <span>
            Catálogo: mesa {spec.bed.shape === "round" ? "redonda " : ""}
            {spec.build_volume.x_mm}×{spec.build_volume.y_mm}×{spec.build_volume.z_mm} mm · bicos {spec.nozzles_mm.map(fmtMm).join(" / ")} mm
            {spec.max_speed_mm_s ? ` · até ${fmtMm(spec.max_speed_mm_s)} mm/s` : ""}
          </span>
        </span>
      ) : (
        <span className="mt-1 block text-xs text-slate-500">Escolha da lista para preencher volume, bico e materiais.</span>
      )}
    </div>
  );
}
