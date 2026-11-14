"""Gera o executável do conector (tela de status) com PyInstaller.

    cd connector
    uv sync --group build
    uv run python packaging/build.py

Saída: connector/dist/ICN-Conector(.exe). O PyInstaller só gera executável para
o sistema em que roda: o .exe do Windows sai do GitHub Actions
(.github/workflows/connector-release.yml) ou de uma máquina Windows.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEP = ";" if sys.platform == "win32" else ":"


def tcl9_args() -> list[str]:
    """Pythons do uv (python-build-standalone) usam Tcl/Tk 9, que o PyInstaller
    ainda não coleta sozinho no Linux. Incluímos as bibliotecas manualmente."""
    if not sys.platform.startswith("linux"):
        return []
    lib = Path(sys.base_prefix) / "lib"
    args: list[str] = []
    for so in sorted(lib.glob("libtcl9*.so")):
        args += ["--add-binary", f"{so}{SEP}."]
    for folder, target in (("tcl9.0", "_tcl_data"), ("tk9.0", "_tk_data")):
        if (lib / folder).is_dir():
            args += ["--add-data", f"{lib / folder}{SEP}{target}"]
    return args


def main() -> int:
    args = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        "ICN-Conector",
        "--collect-submodules",
        "uvicorn",
        "--collect-submodules",
        "websockets",
        "--paths",
        str(ROOT / "src"),
        "--distpath",
        str(ROOT / "dist"),
        "--workpath",
        str(ROOT / "build"),
        "--specpath",
        str(ROOT / "build"),
        *tcl9_args(),
        str(ROOT / "packaging" / "icn_conector.py"),
    ]
    return subprocess.call(args)


if __name__ == "__main__":
    raise SystemExit(main())
