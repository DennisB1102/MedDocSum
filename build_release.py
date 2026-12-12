"""Baut dist/MedDocSum.exe und packt release/MedDocSum-<version>.zip (exe + LIES-MICH.txt)."""
import hashlib
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "app"))
from version import VERSION  # noqa: E402

EXE = ROOT / "dist" / "MedDocSum.exe"
BUILD_DIR = ROOT / "build"
ZIP = ROOT / "release" / f"MedDocSum-{VERSION}.zip"

subprocess.run(
    [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile", "--noconsole",
        "--name", "MedDocSum",
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(BUILD_DIR),
        "--specpath", str(BUILD_DIR),
        "--add-data", f"{ROOT / 'frontend'};frontend",
        "--paths", str(ROOT / "app"),
        str(ROOT / "app" / "main.py"),
    ],
    cwd=ROOT,
    check=True,
)
shutil.rmtree(BUILD_DIR, ignore_errors=True)

ZIP.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as zf:
    zf.write(EXE, "MedDocSum.exe")
    zf.write(ROOT / "release_files" / "LIES-MICH.txt", "LIES-MICH.txt")

print(f"\nVersion {VERSION}")
print(f"Zip:    {ZIP}")
print(f"SHA256: {hashlib.sha256(EXE.read_bytes()).hexdigest()}  (MedDocSum.exe)")
