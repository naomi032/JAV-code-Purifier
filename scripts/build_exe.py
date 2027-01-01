#!/usr/bin/env python3
"""Build the self-contained Windows executables with PyInstaller.

Requirements (build machine only)::

    py -3.12 -m pip install PyQt5 "pyinstaller>=6.0"

Usage::

    py -3.12 scripts/build_exe.py                     # both apps, both formats
    py -3.12 scripts/build_exe.py --target gui        # desktop GUI only
    py -3.12 scripts/build_exe.py --target web        # WebUI / CLI only
    py -3.12 scripts/build_exe.py --format portable   # portable folders + zips
    py -3.12 scripts/build_exe.py --format onefile    # single-file exes

Outputs (under ``dist/``):

* ``JAV-Code-Purifier-<version>-win64.exe`` — single-file desktop GUI
* ``JAV-Code-Purifier-Web-<version>-win64.exe`` — single-file WebUI + CLI
* ``JAV-Code-Purifier-<version>-win64-portable.zip`` — portable GUI folder
* ``JAV-Code-Purifier-Web-<version>-win64-portable.zip`` — portable WebUI / CLI
* ``SHA256SUMS.txt`` — checksums for all built release files

The portable zips unpack to a folder containing an ``.exe`` and an
``_internal`` runtime directory.  They need no temporary-directory extraction
at startup and are the most compatible choice on locked-down machines.

The script is intentionally Windows-only: PyInstaller cannot cross-compile a
Windows executable from Linux or macOS.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
STATIC = SRC / "javpurifier" / "web" / "static"
ICON = STATIC / "assets" / "icon.ico"
DIST = ROOT / "dist"
BUILD = ROOT / "build" / "pyinstaller"

sys.path.insert(0, str(SRC))
from javpurifier import __version__  # noqa: E402


def _version_tuple(version: str) -> tuple:
    parts = []
    for piece in version.split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 4:
        parts.append(0)
    return tuple(parts[:4])


def _version_file(product: str, description: str, filename: str, build_dir: Path) -> Path:
    """Write a PyInstaller VSVersionInfo file for the Windows file properties."""

    version = _version_tuple(__version__)
    version_text = ".".join(str(part) for part in version)
    content = f"""VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={version},
    prodvers={version},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable(
        '040904B0',
        [
          StringStruct('CompanyName', 'naomi032'),
          StringStruct('FileDescription', {description!r}),
          StringStruct('FileVersion', {version_text!r}),
          StringStruct('InternalName', {product!r}),
          StringStruct('OriginalFilename', {filename!r}),
          StringStruct('ProductName', {product!r}),
          StringStruct('ProductVersion', {version_text!r})
        ]
      )
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
    target = build_dir / f"{filename}.version.txt"
    build_dir.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target


def _run(args: list[str], *, cwd: Path = ROOT) -> None:
    print("+", " ".join(args), flush=True)
    subprocess.run(args, cwd=str(cwd), check=True)


def _spec(target: str) -> dict:
    if target == "gui":
        return {
            "name": f"JAV-Code-Purifier-{__version__}-win64",
            "entry": ROOT / "packaging" / "windows" / "gui_entry.py",
            "windowed": True,
            "title": "JAV Code Purifier",
            "description": "JAV Code Purifier desktop file renamer",
        }
    return {
        "name": f"JAV-Code-Purifier-Web-{__version__}-win64",
        "entry": ROOT / "packaging" / "windows" / "web_entry.py",
        "windowed": False,
        "title": "JAV Code Purifier Web",
        "description": "JAV Code Purifier local WebUI and CLI",
    }


def _portable_readme(target: str, name: str) -> str:
    if target == "gui":
        usage = (
            f"Start the desktop app:\n"
            f"  Double-click {name}.exe\n"
        )
    else:
        usage = (
            f"Start the local WebUI:\n"
            f"  Double-click {name}.exe  (starts the local server and opens your browser)\n\n"
            f"Command line examples:\n"
            f"  {name}.exe plan \"D:\\Media\\Library\"\n"
            f"  {name}.exe serve --port 8765 --no-browser\n"
            f"  {name}.exe --version\n"
        )
    return (
        f"JAV Code Purifier {__version__} - Windows x64 portable\n"
        f"======================================================\n\n"
        f"{usage}\n"
        f"Notes\n"
        f"-----\n"
        f"- No Python installation is required; everything needed is bundled.\n"
        f"- Keep this entire folder together. The _internal directory contains the runtime.\n"
        f"- Single-click use: extract the whole archive first, then run the .exe inside.\n"
        f"- Settings, rules and history are stored in your local application data folder:\n"
        f"    %LOCALAPPDATA%\\JAVCodePurifier\\purifier.db\n"
        f"- The app never makes outbound network requests and only renames files after\n"
        f"  you review and confirm the preview. Every batch can be undone.\n"
    )


def _build(target: str, fmt: str) -> Path:
    spec = _spec(target)
    name = spec["name"]
    entry = spec["entry"]
    windowed = spec["windowed"]
    if not entry.is_file():
        raise SystemExit(f"entry point not found: {entry}")
    if not ICON.is_file():
        raise SystemExit(f"icon not found: {ICON}")
    if not STATIC.is_dir():
        raise SystemExit(f"web assets not found: {STATIC}")

    build_dir = BUILD / f"{fmt}-{target}"
    build_dir.mkdir(parents=True, exist_ok=True)
    version_file = _version_file(
        spec["title"], spec["description"], name + ".exe", build_dir
    )
    args = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile" if fmt == "onefile" else "--onedir",
        "--name",
        name,
        "--icon",
        str(ICON),
        "--version-file",
        str(version_file),
        "--paths",
        str(SRC),
        "--add-data",
        f"{STATIC}{os.pathsep}javpurifier/web/static",
        "--distpath",
        str(DIST),
        "--workpath",
        str(build_dir),
        "--specpath",
        str(build_dir),
    ]
    if windowed:
        args.extend(["--windowed", "--hidden-import", "PyQt5.sip"])
    else:
        # The WebUI / CLI is standard-library only; keep the optional GUI
        # toolkit out of this smaller executable.
        args.extend(["--exclude-module", "PyQt5"])
    args.append(str(entry))
    _run(args)

    if fmt == "onefile":
        output = DIST / f"{name}.exe"
        if not output.is_file() or output.stat().st_size < 1_000_000:
            raise SystemExit(f"expected executable was not produced: {output}")
        print(f"built {output} ({output.stat().st_size / 1024 / 1024:.1f} MiB)", flush=True)
        return output

    folder = DIST / name
    exe = folder / f"{name}.exe"
    if not exe.is_file() or not (folder / "_internal").is_dir():
        raise SystemExit(f"expected portable folder was not produced: {folder}")
    archive = DIST / f"{name}-portable.zip"
    with zipfile.ZipFile(
        archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
    ) as zf:
        zf.writestr("README.txt", _portable_readme(target, name))
        for path in sorted(folder.rglob("*")):
            if path.is_file():
                zf.write(path, f"{name}/{path.relative_to(folder).as_posix()}")
    print(f"built {archive} ({archive.stat().st_size / 1024 / 1024:.1f} MiB)", flush=True)
    return archive


def _write_checksums() -> Path:
    lines = []
    for pattern in ("JAV-Code-Purifier-*.exe", "JAV-Code-Purifier-*.zip"):
        for path in sorted(DIST.glob(pattern)):
            digest = hashlib.sha256()
            with path.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
            lines.append(f"{digest.hexdigest()}  {path.name}")
    checksums = DIST / "SHA256SUMS.txt"
    checksums.write_text("\n".join(lines) + "\n", encoding="ascii")
    print(f"wrote {checksums}", flush=True)
    return checksums


def main(argv: list[str] | None = None) -> int:
    if os.name != "nt":
        print("Windows executables can only be built on Windows.", file=sys.stderr)
        return 1
    try:
        import PyInstaller  # noqa: F401
        import PyQt5  # noqa: F401
    except ImportError as error:
        print("Missing build dependency:", error, file=sys.stderr)
        print('Install it with: python -m pip install PyQt5 "pyinstaller>=6.0"', file=sys.stderr)
        return 2

    parser = argparse.ArgumentParser(description="Build Windows executables for JAV Code Purifier")
    parser.add_argument(
        "--target",
        choices=("all", "gui", "web"),
        default="all",
        help="which app to build (default: both)",
    )
    parser.add_argument(
        "--format",
        choices=("all", "onefile", "portable"),
        default="all",
        help="onefile exe, portable folder zip, or both (default: both)",
    )
    args = parser.parse_args(argv)

    DIST.mkdir(parents=True, exist_ok=True)
    targets = ("gui", "web") if args.target == "all" else (args.target,)
    formats = ("portable", "onefile") if args.format == "all" else (args.format,)
    for target in targets:
        for fmt in formats:
            _build(target, fmt)
    _write_checksums()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
