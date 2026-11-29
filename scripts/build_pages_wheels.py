"""Collect the Python wheels the browser build installs, into frontend/pages-public.

The GitHub Pages site runs IfcTriage in the visitor's browser (Pyodide). It loads
Pyodide's own packages from the Pyodide CDN, and everything else from this site,
so it does not depend on PyPI at runtime:

- IfcOpenShell for WebAssembly (modular wheels from ifcopenshell.github.io):
  the core, the three schemas, and the Manifold and OpenCASCADE kernels
- pure-Python dependencies that Pyodide does not ship, at the versions and
  hashes of uv.lock
- IfcTriage itself, built from this checkout

Each wheel lands in a folder named after its content hash, so a browser never
mixes a cached old wheel with a new manifest (GitHub Pages caches 10 minutes).

Usage: ``uv run python scripts/build_pages_wheels.py``
"""

import hashlib
import json
import logging
import shutil
import subprocess
import tomllib
import urllib.parse
import urllib.request
from pathlib import Path

logger = logging.getLogger("pages-wheels")

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "frontend" / "pages-public" / "wheels"

IFCOPENSHELL = "0.9.1+a963c38"
IFCOPENSHELL_BASE = "https://ifcopenshell.github.io/wasm-wheels/modular"
IFCOPENSHELL_PLATFORM = "cp313-cp313-pyemscripten_2025_0_wasm32"
# In install order: each native module needs the ones before it to be loaded.
SCHEMAS = ("ifc2x3", "ifc4", "ifc4x3_add2")
IFCOPENSHELL_MODULES = [
    "ifcopenshell",
    *(f"ifcopenshell_parse_schema_{schema}" for schema in SCHEMAS),
    *(f"ifcopenshell_geometry_mapping_{schema}" for schema in SCHEMAS),
    "ifcopenshell_geometry_kernel_manifold",
    "ifcopenshell_geometry_kernel_opencascade",
]

# Pure-Python packages not in Pyodide; versions come from uv.lock.
FROM_LOCK = ["trimesh", "bcf-client", "xsdata", "isodate", "lark", "python-multipart"]

NOTICE = """\
Python wheels of the IfcTriage browser build, served unchanged.

- ifcopenshell* (IfcOpenShell, LGPL-3.0-or-later): https://github.com/IfcOpenShell/IfcOpenShell
  WebAssembly builds from https://ifcopenshell.github.io/wasm-wheels/
- trimesh (MIT), bcf-client (GPL-3.0), xsdata (MIT), isodate (BSD),
  lark (MIT), python-multipart (Apache-2.0): from PyPI
- ifctriage (AGPL-3.0-or-later): https://github.com/Valairaa/ifctriage

Each wheel contains its license in its .dist-info directory.
"""


def download(url: str, target: Path, sha256: str | None = None) -> None:
    """Download `url` to `target`, checking the hash if given."""
    with urllib.request.urlopen(url, timeout=60) as response:  # noqa: S310
        data = response.read()
    if sha256 and hashlib.sha256(data).hexdigest() != sha256:
        raise ValueError(f"Hash mismatch for {url}")
    target.write_bytes(data)
    logger.info("%-70s %6.1f MB", target.name, len(data) / 1e6)


def ifcopenshell_wheels() -> list[str]:
    """Download the IfcOpenShell WebAssembly modules; return their file names."""
    names = []
    version = urllib.parse.quote(IFCOPENSHELL)
    for module in IFCOPENSHELL_MODULES:
        name = f"{module}-{IFCOPENSHELL}-{IFCOPENSHELL_PLATFORM}.whl"
        file = f"{module}-{version}-{IFCOPENSHELL_PLATFORM}.whl"
        download(f"{IFCOPENSHELL_BASE}/{version}/{file}", OUT / name)
        names.append(name)
    pure = f"ifcopenshell_pure_python-{IFCOPENSHELL}-py3-none-any.whl"
    download(
        f"{IFCOPENSHELL_BASE}/{version}/ifcopenshell_pure_python-{version}-py3-none-any.whl",
        OUT / pure,
    )
    return [*names, pure]


def locked_wheels() -> list[str]:
    """Download the pure-Python wheels at the versions of uv.lock."""
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    packages = {p["name"]: p for p in lock["package"]}
    names = []
    for name in FROM_LOCK:
        package = packages[name]
        wheel = next(
            w for w in package.get("wheels", []) if w["url"].endswith("-none-any.whl")
        )
        filename = urllib.parse.unquote(wheel["url"].rsplit("/", 1)[1])
        sha256 = wheel["hash"].removeprefix("sha256:")
        download(wheel["url"], OUT / filename, sha256)
        names.append(filename)
    return names


def app_wheel() -> str:
    """Build the IfcTriage wheel from this checkout."""
    subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(OUT), "--quiet"],
        cwd=ROOT,
        check=True,
    )
    return next(p.name for p in OUT.glob("ifctriage-*.whl"))


def main() -> None:
    """Fill frontend/pages-public/wheels and write its manifest."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    manifest = {
        "wheels": [_by_hash(n) for n in ifcopenshell_wheels() + locked_wheels()],
        "app": _by_hash(app_wheel()),
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2))
    (OUT / "NOTICE.txt").write_text(NOTICE)
    wheels = list(OUT.glob("*/*.whl"))
    total = sum(p.stat().st_size for p in wheels) / 1e6
    logger.info("%d wheels, %.1f MB -> %s", len(wheels), total, OUT)


def _by_hash(name: str) -> str:
    """Move a wheel into a folder named after its content; return its path."""
    path = OUT / name
    digest = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    (OUT / digest).mkdir(exist_ok=True)
    path.rename(OUT / digest / name)
    return f"{digest}/{name}"


if __name__ == "__main__":
    main()
