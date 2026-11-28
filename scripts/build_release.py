"""Build and smoke-test a native portable bundle, archive, and checksum."""

import hashlib
import os
import platform
import shutil
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from devshot import __version__


def main() -> None:
    import PyInstaller.__main__

    system = platform.system().lower()
    if system not in ("windows", "linux"):
        raise SystemExit("v1 builds target Windows and Linux.")
    output = ROOT / "dist"
    os.environ.setdefault("PYINSTALLER_CONFIG_DIR", str(ROOT / "build" / "pyinstaller-cache"))
    args = [
        "--noconfirm", "--clean", "--onedir", "--name", "Devshot",
        "--distpath", str(output), "--workpath", str(ROOT / "build" / "pyinstaller"),
        "--specpath", str(ROOT / "build"), "--paths", str(ROOT),
        "--exclude-module", "PySide6.QtQml", "--exclude-module", "PySide6.QtQuick",
        "--exclude-module", "PySide6.QtMultimedia",
        "--exclude-module", "PIL.AvifImagePlugin",
    ]
    if system == "windows":
        args.append("--windowed")
    else:
        args.extend(["--hidden-import", "PySide6.QtDBus"])
    args.append(str(ROOT / "scripts" / "launcher.py"))
    PyInstaller.__main__.run(args)
    bundle = output / "Devshot"
    if system == "windows":
        # The application paints with raster Qt Widgets and does not use OpenGL.
        (bundle / "_internal" / "PySide6" / "opengl32sw.dll").unlink(missing_ok=True)
    for name in ("README.md", "HOW_TO_USE.md", "RELEASE.md", "THIRD_PARTY_NOTICES.md", "LICENSE"):
        if (ROOT / name).exists():
            shutil.copy2(ROOT / name, bundle / name)
    # Keep original notices, including notices embedded in distribution metadata.
    packages = ["PySide6", "PySide6_Essentials", "PySide6_Addons", "shiboken6", "Pillow", "mss", "pyinstaller"]
    if system == "windows":
        packages.append("keyboard")
    for name in packages:
        try:
            package = distribution(name)
        except PackageNotFoundError:
            continue  # The Essentials installation has no meta/Addons packages.
        for file in package.files or []:
            if any(word in str(file).lower() for word in ("license", "copying", "notice")):
                source = Path(package.locate_file(file))
                if source.is_file():
                    relative = Path(*file.parts)
                    if relative.is_absolute() or ".." in relative.parts:
                        continue
                    destination = bundle / "licenses" / name / relative
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, destination)
    extra_licenses = ROOT / "licenses"
    if not all((extra_licenses / name).is_file() for name in ("LGPL-3.0-only.txt", "GPL-3.0-only.txt")):
        raise RuntimeError("Missing Qt notices. Run python scripts/fetch_licenses.py first.")
    if extra_licenses.exists():
        shutil.copytree(extra_licenses, bundle / "licenses" / "upstream", dirs_exist_ok=True)
    for name in ("LICENSE.txt", "LICENSE"):
        source = Path(sys.base_prefix) / name
        if source.is_file():
            shutil.copy2(source, bundle / "licenses" / "Python-LICENSE.txt")
    # Ship the matching application source alongside replaceable Qt libraries.
    shutil.copytree(ROOT / "devshot", bundle / "source" / "devshot",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"), dirs_exist_ok=True)
    shutil.copy2(ROOT / "pyproject.toml", bundle / "source" / "pyproject.toml")
    shutil.copy2(ROOT / "README.md", bundle / "source" / "README.md")
    shutil.copytree(ROOT / "scripts", bundle / "source" / "scripts",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"), dirs_exist_ok=True)
    shutil.copy2(ROOT / "requirements-build.txt", bundle / "source" / "requirements-build.txt")
    shutil.copytree(extra_licenses, bundle / "source" / "licenses", dirs_exist_ok=True)
    executable = bundle / ("Devshot.exe" if system == "windows" else "Devshot")
    subprocess.run([str(executable), "--self-test"], check=True, timeout=60)
    release = ROOT / "release"
    release.mkdir(exist_ok=True)
    archive_name = f"Devshot-{__version__}-{system}-{platform.machine().lower()}"
    archive = Path(shutil.make_archive(str(release / archive_name),
                                     "zip" if system == "windows" else "gztar",
                                     root_dir=output, base_dir="Devshot"))
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_name(archive.name + ".sha256").write_text(
        f"{digest}  {archive.name}\n", encoding="utf-8"
    )
    print(f"Built and smoke-tested: {archive}")


if __name__ == "__main__":
    main()
