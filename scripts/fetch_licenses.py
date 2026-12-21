"""Refresh verbatim Qt license texts from the pinned upstream release."""

from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://raw.githubusercontent.com/pyside/pyside-setup/v6.11.1/LICENSES/"


def main() -> None:
    folder = ROOT / "licenses"
    folder.mkdir(exist_ok=True)
    for name in ("LGPL-3.0-only.txt", "GPL-3.0-only.txt"):
        with urlopen(BASE + name, timeout=20) as response:
            text = response.read()
        if b"GENERAL PUBLIC LICENSE" not in text:
            raise RuntimeError("Unexpected license download: " + name)
        (folder / name).write_bytes(text)


if __name__ == "__main__":
    main()
