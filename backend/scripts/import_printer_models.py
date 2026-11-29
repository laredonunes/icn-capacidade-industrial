"""Gera o catálogo de modelos de impressora a partir dos perfis do OrcaSlicer.

    cd backend && uv run python scripts/import_printer_models.py            # baixa os perfis
    cd backend && uv run python scripts/import_printer_models.py --profiles ~/OrcaSlicer/resources/profiles

Saída: src/icn_backend/data/printer_models.json (versionado; rodar de novo para
atualizar). Só entram dados técnicos (mesa, altura, bicos, limites de
velocidade e aceleração, materiais padrão); nada de G-code nem imagens.

Cada fabricante tem uma pasta com machine/*.json. Um arquivo "machine_model"
descreve o modelo (bicos, materiais padrão); os presets "machine" com
instantiation=true são as variantes por bico e herdam campos via "inherits".
"""

import argparse
import json
import re
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src" / "icn_backend" / "data" / "printer_models.json"
REPO = "https://github.com/OrcaSlicer/OrcaSlicer.git"
SKIP_VENDORS = {"Custom", "OrcaArena"}  # perfis genéricos e de teste
MATERIAL = re.compile(r"\b(PLA|PETG|PCTG|PET|ABS|ASA|TPU|PC|PA\d*|PPA|PVA|HIPS|PP|PEEK|PEI|PPS)(-[A-Z]{2})?\b")


VENDOR_NAMES = {"BBL-3DP": "Bambu Lab"}


def vendor_name(family: str) -> str:
    """'VoronDesign' -> 'Voron'; 'RatRig_V-Core' -> 'RatRig'; 'BBL-3DP' -> 'Bambu Lab'."""
    if family in VENDOR_NAMES:
        return VENDOR_NAMES[family]
    return re.sub(r"Design$", "", family.split("_")[0]) or family


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def first(value, default=None):
    if isinstance(value, list):
        return value[0] if value else default
    return default if value in (None, "") else value


def number(value) -> float | None:
    try:
        return float(str(first(value)).rstrip("%"))
    except (TypeError, ValueError):
        return None


def load_vendor(folder: Path) -> tuple[dict[str, dict], list[dict]]:
    """(presets por nome, modelos) de um fabricante."""
    presets: dict[str, dict] = {}
    models: list[dict] = []
    for f in sorted((folder / "machine").rglob("*.json")):  # alguns têm subpastas (Elegoo)
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            print(f"ignorado {f}: {exc}", file=sys.stderr)
            continue
        if data.get("type") == "machine_model":
            models.append(data)
        elif data.get("type") == "machine" and data.get("name"):
            presets[data["name"]] = data
    return presets, models


def resolve(name: str, presets: dict[str, dict], seen: tuple = ()) -> dict:
    """Preset com os campos herdados (o filho vence)."""
    preset = presets.get(name)
    if preset is None or name in seen:
        return {}
    parent = resolve(preset["inherits"], presets, (*seen, name)) if preset.get("inherits") else {}
    return {**parent, **preset}


def bed_from(area: list[str]) -> dict | None:
    try:
        points = [tuple(float(v) for v in p.split("x")) for p in area]
    except (ValueError, AttributeError):
        return None
    if len(points) < 3:
        return None
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return {
        "shape": "round" if len(points) > 8 else "rect",  # delta: polígono com dezenas de pontos
        "x_min": round(min(xs), 1),
        "y_min": round(min(ys), 1),
        "x_max": round(max(xs), 1),
        "y_max": round(max(ys), 1),
    }


def materials_from(default_materials: str) -> list[str]:
    found: list[str] = []
    for item in default_materials.split(";"):
        name = item.split("@")[0].upper()
        for base, suffix in MATERIAL.findall(name):
            material = base + suffix
            if material not in found:
                found.append(material)
    return found


def build(profiles: Path) -> list[dict]:
    catalog: dict[str, dict] = {}
    for folder in sorted(p for p in profiles.iterdir() if p.is_dir() and (p / "machine").is_dir()):
        if folder.name in SKIP_VENDORS:
            continue
        presets, models = load_vendor(folder)
        variants: dict[str, list[dict]] = {}
        for name, preset in presets.items():
            if preset.get("instantiation") == "true" and preset.get("printer_model"):
                variants.setdefault(preset["printer_model"], []).append(resolve(name, presets))
        for model in models:
            found = variants.get(model["name"])
            if not found:
                continue
            # a variante 0.4 é a de referência (todas costumam ter a mesma mesa)
            found.sort(key=lambda v: abs((number(v.get("nozzle_diameter")) or 0.4) - 0.4))
            ref = found[0]
            bed = bed_from(ref.get("printable_area") or [])
            height = number(ref.get("printable_height"))
            if bed is None or not height:
                continue
            nozzles = sorted({n for v in found if (n := number(v.get("nozzle_diameter")))})
            vendor = vendor_name(model.get("family") or folder.name)
            model_id = slug(model["name"] if model["name"].lower().startswith(vendor.lower()) else f"{vendor} {model['name']}")
            entry = {
                "model_id": model_id,
                "vendor": vendor,
                "name": model["name"],
                "build_volume": {
                    "x_mm": round(bed["x_max"] - bed["x_min"]),
                    "y_mm": round(bed["y_max"] - bed["y_min"]),
                    "z_mm": round(height),
                },
                "bed": bed,
                "nozzles_mm": nozzles,
                "max_speed_mm_s": number(ref.get("machine_max_speed_x")),
                "max_accel_mm_s2": number(ref.get("machine_max_acceleration_x")),
                "gcode_flavor": first(ref.get("gcode_flavor")),
                "materials": materials_from(model.get("default_materials", "")),
            }
            if model_id in catalog:
                print(f"repetido: {model_id} ({folder.name})", file=sys.stderr)
                continue
            catalog[model_id] = entry
    return sorted(catalog.values(), key=lambda e: (e["vendor"].lower(), e["name"].lower()))


def fetch(dest: Path) -> tuple[Path, str]:
    """Clone raso só com resources/profiles."""
    run = lambda *a: subprocess.run(a, check=True, cwd=dest if a[0] == "git" and a[1] != "clone" else None)  # noqa: E731
    run("git", "clone", "--quiet", "--depth", "1", "--filter=blob:none", "--sparse", REPO, str(dest))
    run("git", "-C", str(dest), "sparse-checkout", "set", "resources/profiles")
    commit = subprocess.run(["git", "-C", str(dest), "rev-parse", "HEAD"], check=True, capture_output=True, text=True)
    return dest / "resources" / "profiles", commit.stdout.strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--profiles", type=Path, help="pasta resources/profiles de um clone do OrcaSlicer")
    parser.add_argument("--commit", default="", help="commit dos perfis (só com --profiles)")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        if args.profiles:
            profiles, commit = args.profiles.expanduser(), args.commit
        else:
            profiles, commit = fetch(Path(tmp) / "orca")
        models = build(profiles)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    document = {
        "source": "OrcaSlicer resources/profiles (AGPL-3.0), https://github.com/OrcaSlicer/OrcaSlicer",
        "commit": commit,
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%d"),
        "models": models,
    }
    OUT.write_text(json.dumps(document, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    vendors = len({m["vendor"] for m in models})
    print(f"{len(models)} modelos de {vendors} fabricantes -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
