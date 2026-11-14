"""Monta o pacote da Lambda em backend/build/lambda (Python 3.12, arm64).

    cd backend && uv run python scripts/build_lambda.py

Dependências de terceiros vêm como wheels binárias para Linux arm64; o backend
e o conector (dependência local) entram sem dependências extras.
"""

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "build" / "lambda"
PLATFORM = ["--python-platform", "aarch64-manylinux2014", "--python-version", "3.12"]


def run(*args: str) -> None:
    print("+", " ".join(args), flush=True)
    subprocess.run(args, check=True, cwd=ROOT)


def main() -> int:
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    requirements = ROOT / "build" / "requirements.txt"
    exported = subprocess.run(
        ["uv", "export", "--frozen", "--no-dev", "--no-hashes", "--no-emit-project", "--no-header"],
        check=True, cwd=ROOT, capture_output=True, text=True,
    ).stdout
    third_party = [
        line for line in exported.splitlines()
        if line.strip() and not line.lstrip().startswith(("#", "-e", ".", "/")) and "file://" not in line
    ]
    requirements.write_text("\n".join(third_party) + "\n")
    run("uv", "pip", "install", "--quiet", "--target", str(OUT), *PLATFORM, "--only-binary", ":all:", "-r", str(requirements))
    run("uv", "pip", "install", "--quiet", "--target", str(OUT), *PLATFORM, "--no-deps", "../connector", ".")
    for junk in [*OUT.rglob("__pycache__"), *OUT.glob("*.dist-info/RECORD")]:
        shutil.rmtree(junk, ignore_errors=True) if junk.is_dir() else junk.unlink()
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file()) / 1_048_576
    print(f"pacote em {OUT} ({size:.1f} MB descompactado)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
