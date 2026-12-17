"""Build the cross-platform scripted module ZIP with just the Python standard library."""

import hashlib
import zipfile
from pathlib import Path

from StraightenedVessel.StraightenedVesselLib import __version__

ROOT = Path(__file__).resolve().parent
MODULE = "StraightenedVessel"

# Explicitly enumerate every file so that local scans, logs and Python caches stay private.
MODULE_FILES = (
    "StraightenedVessel.py",
    "StraightenedVesselLib/__init__.py",
    "StraightenedVesselLib/geometry.py",
    "StraightenedVesselLib/demo.py",
    "StraightenedVesselLib/editing.py",
)
GUIDE_FILES = ("START HERE.html", "guide/install.png", "guide/demo.png", "guide/editor.png")


def build():
    destination = ROOT / "dist" / f"{MODULE}-{__version__}.zip"
    destination.parent.mkdir(exist_ok=True)
    files = {name: ROOT / MODULE / name for name in MODULE_FILES}
    files.update({name: ROOT / name for name in GUIDE_FILES})
    temporary = destination.with_suffix(".tmp")
    with zipfile.ZipFile(temporary, "w") as archive:
        for name, source in files.items():
            contents = source.read_bytes()
            if source.suffix == ".py":
                compile(contents, name, "exec")
            # Fixed timestamps and file permissions keep identical builds reproducible.
            entry = zipfile.ZipInfo(f"{MODULE}/{name}", date_time=(2026, 12, 17, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, contents, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    with zipfile.ZipFile(temporary) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("Archive verification failed.")
    temporary.replace(destination)
    return destination


if __name__ == "__main__":
    package = build()
    print(package)
    print("SHA-256", hashlib.sha256(package.read_bytes()).hexdigest())
