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


def _app_icon(system: str) -> Path:
    from PIL import Image, ImageDraw

    path = ROOT / "build" / ("Devshot.ico" if system == "windows" else "devshot.png")
    path.parent.mkdir(exist_ok=True)
    icon = Image.new("RGBA", (256, 256))
    draw = ImageDraw.Draw(icon)
    draw.ellipse((12, 12, 244, 244), fill="#C0392B")
    draw.ellipse((64, 64, 192, 192), fill="#ffffff")
    draw.ellipse((92, 92, 164, 164), fill="#C0392B")
    if system == "windows":
        icon.save(path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (256, 256)])
    else:
        icon.save(path)
    return path


def _write_checksum(path: Path) -> None:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    path.with_name(path.name + ".sha256").write_text(f"{digest.hexdigest()}  {path.name}\n", encoding="utf-8")


def _linux_setup(archive: Path, machine: str) -> Path:
    header = (ROOT / "scripts" / "linux-setup.sh").read_text(encoding="ascii")
    header = header.rstrip("\n") + "\n"
    header = header.replace("@ARCH@", machine).replace("@PAYLOAD_LINE@", str(header.count("\n") + 1))
    setup = archive.with_name(archive.name.removesuffix(".tar.gz") + "-Setup.run")
    with setup.open("wb") as target, archive.open("rb") as payload:
        target.write(header.encode("ascii"))
        shutil.copyfileobj(payload, target)
    setup.chmod(0o755)
    _write_checksum(setup)
    return setup


def main() -> None:
    import PyInstaller.__main__

    system = platform.system().lower()
    if system not in ("windows", "linux"):
        raise SystemExit("v1 builds target Windows and Linux.")
    output = ROOT / "dist"
    icon = _app_icon(system)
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
        args.extend(["--windowed", "--icon", str(icon)])
    else:
        args.extend(["--hidden-import", "PySide6.QtDBus"])
    args.append(str(ROOT / "scripts" / "launcher.py"))
    PyInstaller.__main__.run(args)
    bundle = output / "Devshot"
    if system == "windows":
        # The application paints with raster Qt Widgets and does not use OpenGL.
        (bundle / "_internal" / "PySide6" / "opengl32sw.dll").unlink(missing_ok=True)
    else:
        shutil.copy2(icon, bundle / icon.name)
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
    _write_checksum(archive)
    print(f"Built and smoke-tested: {archive}")
    if system == "windows" and platform.machine().lower() in ("amd64", "x86_64"):
        from build_windows_installer import build_installer

        build_installer(bundle, release, icon)
    elif system == "linux":
        print(f"Built per-user Linux installer: {_linux_setup(archive, platform.machine().lower())}")


if __name__ == "__main__":
    main()
