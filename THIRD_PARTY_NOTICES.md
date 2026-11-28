# Third-party components

Devshot uses unmodified third-party components. Their notices and licenses apply
independently of the application's source license. Portable builds include
available distribution notices under `licenses/` and the matching application
source under `source/`.

| Component | Version | Upstream license / source |
| --- | --- | --- |
| PySide6 / Shiboken | 6.11.1 | LGPL-3.0-only or GPL alternatives; https://code.qt.io/pyside/pyside-setup.git/ |
| Qt Core, GUI, Widgets, Network, D-Bus | bundled by PySide6 | LGPLv3/GPL/commercial alternatives and component notices; https://www.qt.io/licensing/ |
| Pillow | 12.2.0 | HPND and bundled-library notices; https://github.com/python-pillow/Pillow |
| MSS | 10.2.0 | MIT; https://github.com/BoboTiG/python-mss |
| keyboard (Windows) | 0.13.5 | MIT; https://github.com/boppreh/keyboard |
| Python | build interpreter version | PSF license and bundled notices; https://www.python.org/downloads/source/ |
| PyInstaller bootloader | 6.22.3 | GPL with distribution exception; https://pyinstaller.org/en/stable/license.html |

PySide/Shiboken source for the pinned release:
https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.11.1-src/

Qt source is available from https://download.qt.io/official_releases/qt/6.11/ .
The included Qt libraries remain separate shared libraries in the portable
folder. They may be replaced with interface-compatible builds; this application
does not prohibit modification or reverse engineering for debugging changes to
those libraries. Matching application source and build instructions are included
to allow rebuilding with modified dependencies.

License text copies under `licenses/` are taken verbatim from upstream. Additional
notices included in dependency distributions remain applicable.
