"""Build Devshot's per-user MSI with the Windows Installer API and MakeCab."""

from __future__ import annotations

import ctypes
import hashlib
import os
import subprocess
import sys
import tempfile
import uuid
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from devshot import __version__
from devshot.utils.windows_install import INSTALL_KEY, STARTUP_LINK, STARTUP_TEMPLATE

_UPGRADE_ID = uuid.UUID("72c21cf7-fedd-410a-8c08-cdd2a7697a43")
_CABINET = "Devshot.cab"


def _guid(value: uuid.UUID) -> str:
    return "{" + str(value).upper() + "}"


def _check(result: int, operation: str) -> None:
    if result:
        raise OSError(f"{operation} failed with Windows Installer error {result}.")


class _MsiDatabase:
    def __init__(self, path: Path, work: Path) -> None:
        self._api = ctypes.WinDLL("msi")
        self._work = work

        uint = ctypes.c_uint
        string = ctypes.c_wchar_p
        pointer = ctypes.c_void_p
        output = ctypes.POINTER(uint)
        signatures = {
            "MsiOpenDatabaseW": (string, pointer, output),
            "MsiCloseHandle": (uint,),
            "MsiGetSummaryInformationW": (uint, string, uint, output),
            "MsiSummaryInfoSetPropertyW": (uint, uint, uint, ctypes.c_int, pointer, string),
            "MsiSummaryInfoPersist": (uint,),
            "MsiDatabaseImportW": (uint, string, string),
            "MsiDatabaseOpenViewW": (uint, string, output),
            "MsiCreateRecord": (uint,),
            "MsiRecordSetStringW": (uint, uint, string),
            "MsiRecordSetStreamW": (uint, uint, string),
            "MsiViewExecute": (uint, uint),
            "MsiDatabaseCommit": (uint,),
        }
        for name, args in signatures.items():
            function = getattr(self._api, name)
            function.argtypes = args
            function.restype = uint

        handle = uint()
        # MSIDBOPEN_CREATE is an integer constant passed in a pointer argument.
        _check(self._api.MsiOpenDatabaseW(str(path), 3, ctypes.byref(handle)), "Create MSI")
        self._handle = handle.value

    def close(self) -> None:
        self._api.MsiCloseHandle(self._handle)

    @contextmanager
    def _temporary_handle(self, function, *args):
        handle = ctypes.c_uint()
        _check(function(*args, ctypes.byref(handle)), function.__name__)
        try:
            yield handle.value
        finally:
            self._api.MsiCloseHandle(handle.value)

    def write_summary(self) -> None:
        # Template x64 and schema 200 describe a 64-bit package. Word count
        # flags 2 and 8 mark compressed files and a package needing no elevation.
        values = {
            1: 1252, 2: "Devshot", 3: "Devshot Windows Setup", 4: "Devshot",
            7: "x64;1033", 9: _guid(uuid.uuid4()), 14: 200, 15: 10,
        }
        with self._temporary_handle(self._api.MsiGetSummaryInformationW,
                                    self._handle, None, len(values)) as summary:
            for key, value in values.items():
                args = (2 if key == 1 else 3, value, None, None) if isinstance(value, int) else (30, 0, None, value)
                _check(self._api.MsiSummaryInfoSetPropertyW(summary, key, *args), f"Summary property {key}")
            _check(self._api.MsiSummaryInfoPersist(summary), "Write MSI summary")

    def table(self, name: str, columns: str, types: str, keys: str, rows) -> None:
        path = self._work / (name + ".idt")
        headers = (columns.split(), types.split(), [name, *keys.split()])
        with path.open("w", encoding="cp1252", newline="\r\n") as output:
            for row in (*headers, *rows):
                output.write("\t".join(str(cell) for cell in row) + "\n")
        _check(self._api.MsiDatabaseImportW(self._handle, str(path.parent), path.name),
               f"Import {name}")

    def add_stream(self, table: str, data_column: str, name: str, path: Path) -> None:
        sql = f"INSERT INTO `{table}` (`Name`, `{data_column}`) VALUES (?, ?)"
        record = self._api.MsiCreateRecord(2)
        if not record:
            raise OSError("Could not create an MSI record.")
        try:
            _check(self._api.MsiRecordSetStringW(record, 1, name), "Name MSI stream")
            _check(self._api.MsiRecordSetStreamW(record, 2, str(path)), "Read MSI stream")
            with self._temporary_handle(self._api.MsiDatabaseOpenViewW, self._handle, sql) as view:
                _check(self._api.MsiViewExecute(view, record), "Write MSI stream")
        finally:
            self._api.MsiCloseHandle(record)

    def commit(self) -> None:
        _check(self._api.MsiDatabaseCommit(self._handle), "Commit MSI")


def _short_name(name: str, index: int, prefix: str, extension: str = "") -> str:
    short = f"{prefix}{index:07d}{extension}"
    return f"{short}|{name}"


def _catalog(bundle: Path):
    paths = sorted(
        (p.relative_to(bundle) for p in bundle.rglob("*") if p.is_file()),
        key=lambda p: (len(p.parts), str(p).casefold()),
    )
    if Path("Devshot.exe") not in paths:
        raise ValueError("The portable Devshot.exe must be built before the installer.")

    directories = [
        ("TARGETDIR", "", "SourceDir"),
        ("LocalAppDataFolder", "TARGETDIR", "."),
        ("UserPrograms", "LocalAppDataFolder", "Programs"),
        ("INSTALLDIR", "UserPrograms", "Devshot"),
        ("DesktopFolder", "TARGETDIR", "."),
        ("ProgramMenuFolder", "TARGETDIR", "."),
        ("StartupFolder", "TARGETDIR", "."),
    ]
    directory_ids = {Path("."): "INSTALLDIR"}
    files_by_directory = defaultdict(list)
    for relative in paths:
        parent = Path(".")
        for part in relative.parts[:-1]:
            directory = parent / part
            if directory not in directory_ids:
                index = len(directory_ids)
                key = f"D{index}"
                directory_ids[directory] = key
                directories.append((key, directory_ids[parent], _short_name(part, index, "D")))
            parent = directory
        files_by_directory[parent].append(relative)

    components = []
    registry = []
    files = []
    payload = []
    feature_components = []
    for directory, directory_files in files_by_directory.items():
        key = "C_" + directory_ids[directory]
        key_path = "R_" + directory_ids[directory]
        identity = _guid(uuid.uuid5(_UPGRADE_ID, str(directory).casefold()))
        # 0x100 is a 64-bit component and 0x004 selects an HKCU registry key path.
        components.append((key, identity, directory_ids[directory], 260, "", key_path))
        registry.append((key_path, 1, INSTALL_KEY + r"\Components", key, "1", key))
        feature_components.append(("Devshot", key))
        for relative in directory_files:
            index = len(payload) + 1
            file_id = "DevshotExe" if relative == Path("Devshot.exe") else f"F{index}"
            name = _short_name(relative.name, index, "F", relative.suffix[:4].upper())
            files.append((file_id, key, name, (bundle / relative).stat().st_size, "", "", 512, index))
            payload.append((file_id, relative))
    return directories, components, registry, files, feature_components, payload


def _make_cabinet(bundle: Path, work: Path, payload) -> Path:
    relative_work = os.path.relpath(work, bundle)
    directive = work / "cabinet.ddf"
    lines = [
        ".OPTION EXPLICIT",
        f".Set CabinetNameTemplate={_CABINET}",
        f'.Set DiskDirectoryTemplate="{relative_work}"',
        f'.Set RptFileName="{Path(relative_work) / "cabinet.rpt"}"',
        f'.Set InfFileName="{Path(relative_work) / "cabinet.inf"}"',
        ".Set MaxDiskSize=0",
        ".Set Cabinet=ON",
        ".Set Compress=ON",
        ".Set CompressionType=LZX",
        ".Set CompressionMemory=21",
    ]
    lines.extend(f'"{relative}" "{file_id}"' for file_id, relative in payload)
    directive.write_text("\n".join(lines) + "\n", encoding="cp1252")
    result = subprocess.run(["makecab.exe", "/F", str(directive)], cwd=bundle, capture_output=True)
    cabinet = work / _CABINET
    if result.returncode != 0 or not cabinet.is_file():
        raise RuntimeError(result.stdout.decode(errors="replace") + result.stderr.decode(errors="replace"))
    return cabinet


def _write_tables(db: _MsiDatabase, catalog, product_code: str) -> None:
    directories, components, registry, files, feature_components, payload = catalog
    registry.extend([
        ("InstalledExe", 1, INSTALL_KEY, "Executable", "[#DevshotExe]", "C_INSTALLDIR"),
        ("InstalledProduct", 1, INSTALL_KEY, "ProductCode", "[ProductCode]", "C_INSTALLDIR"),
    ])
    db.table("Property", "Property Value", "s72 l0", "Property", [
        ("ProductCode", product_code), ("ProductLanguage", "1033"),
        ("ProductName", "Devshot"), ("ProductVersion", __version__),
        ("Manufacturer", "Devshot"), ("UpgradeCode", _guid(_UPGRADE_ID)),
        ("LIMITUI", "1"), ("ARPNOMODIFY", "1"), ("ARPPRODUCTICON", "Devshot.exe"),
        ("SecureCustomProperties", "DEVSHOT_UPGRADE_FOUND;DEVSHOT_STARTUP_FOUND"),
    ])
    # Major upgrade: a newer MSI finds any older Devshot (same UpgradeCode) and
    # removes it first, so versions never pile up side by side in Apps.
    # Attributes 1 = migrate feature states; VersionMax is exclusive.
    db.table("Upgrade", "UpgradeCode VersionMin VersionMax Language Attributes Remove ActionProperty",
             "s38 S20 S20 S255 i4 S255 s72", "UpgradeCode VersionMin VersionMax Language Attributes",
             [(_guid(_UPGRADE_ID), "", __version__, "", 1, "", "DEVSHOT_UPGRADE_FOUND")])
    # Remember the user's opt-in before RemoveExistingProducts deletes the old
    # Startup link. AppSearch uses the redirected per-user Startup folder.
    db.table("Signature", "Signature FileName MinVersion MaxVersion MinSize MaxSize MinDate MaxDate Languages",
             "s72 s255 S20 S20 I4 I4 I4 I4 S255", "Signature",
             [("DevshotStartupLink", "DEVBAC~1|" + STARTUP_LINK, "", "", "", "", "", "", "")])
    db.table("DrLocator", "Signature_ Parent Path Depth", "s72 S72 S255 I2", "Signature_ Parent Path",
             [("DevshotStartupLink", "", "[StartupFolder]", 0)])
    db.table("AppSearch", "Property Signature_", "s72 s72", "Property Signature_",
             [("DEVSHOT_STARTUP_FOUND", "DevshotStartupLink")])
    # A conditional component restores the shortcut only for opted-in upgrades.
    components.append(("C_Startup", _guid(uuid.uuid5(_UPGRADE_ID, "startup-shortcut")), "StartupFolder",
                       260, "DEVSHOT_UPGRADE_FOUND AND DEVSHOT_STARTUP_FOUND", "R_Startup"))
    registry.append(("R_Startup", 1, INSTALL_KEY + r"\Components", "C_Startup", "1", "C_Startup"))
    feature_components.append(("Devshot", "C_Startup"))
    db.table("Directory", "Directory Directory_Parent DefaultDir", "s72 S72 l255", "Directory", directories)
    db.table("Component", "Component ComponentId Directory_ Attributes Condition KeyPath",
             "s72 S38 s72 i2 S255 S72", "Component", components)
    db.table("Registry", "Registry Root Key Name Value Component_",
             "s72 i2 l255 L255 L0 s72", "Registry", registry)
    db.table("File", "File Component_ FileName FileSize Version Language Attributes Sequence",
             "s72 s72 l255 i4 S72 S20 I2 i2", "File", files)
    db.table("Feature", "Feature Feature_Parent Title Description Display Level Directory_ Attributes",
             "s38 S38 L64 L255 I2 i2 S72 i2", "Feature",
             [("Devshot", "", "Devshot", "Screenshot and annotation utility", 1, 1, "INSTALLDIR", 0)])
    db.table("FeatureComponents", "Feature_ Component_", "s38 s72", "Feature_ Component_", feature_components)
    db.table("Media", "DiskId LastSequence DiskPrompt Cabinet VolumeLabel Source",
             "i2 i2 L64 S255 S32 S72", "DiskId", [(1, len(payload), "", "#" + _CABINET, "", "")])
    db.table("Shortcut",
             "Shortcut Directory_ Name Component_ Target Arguments Description Hotkey Icon_ IconIndex ShowCmd WkDir",
             "s72 s72 l128 s72 s72 S255 L255 I2 S72 I2 I2 S72", "Shortcut", [
                 ("Desktop", "DesktopFolder", "Devshot", "C_INSTALLDIR", "[#DevshotExe]",
                  "", "Open Devshot", "", "", "", 1, "INSTALLDIR"),
                 ("StartMenu", "ProgramMenuFolder", "Devshot", "C_INSTALLDIR", "[#DevshotExe]",
                  "", "Open Devshot", "", "", "", 1, "INSTALLDIR"),
                 ("StartupTemplate", "INSTALLDIR", "DEVSTA~1|" + STARTUP_TEMPLATE, "C_INSTALLDIR",
                  "[#DevshotExe]", "--background", "Start Devshot in the system tray", "", "", "", 1, "INSTALLDIR"),
                 ("RestoreStartup", "StartupFolder", "DEVBAC~1|" + STARTUP_LINK, "C_Startup",
                  "[#DevshotExe]", "--background", "Start Devshot in the system tray", "", "", "", 1, "INSTALLDIR"),
             ])
    db.table("RemoveFile", "FileKey Component_ FileName DirProperty InstallMode",
             "s72 s72 L255 s72 i2", "FileKey",
             [("StartupLink", "C_INSTALLDIR", "DEVBAC~1|" + STARTUP_LINK, "StartupFolder", 2)])
    db.table("Icon", "Name Data", "s72 v0", "Name", [])
    db.table("CustomAction", "Action Type Source Target", "s72 i2 S72 S255", "Action", [
        # Type 18 calls the installed EXE. Async/continue avoids waiting on the tray app.
        ("LaunchDevshot", 210, "DevshotExe", ""),
        # Type 34 runs the old installed EXE; +64 ignores failures. Quitting the
        # running tray app first keeps its files from being locked during the upgrade.
        ("QuitOldDevshot", 98, "INSTALLDIR", '"[INSTALLDIR]Devshot.exe" --quit'),
    ])
    db.table("InstallExecuteSequence", "Action Condition Sequence", "s72 S255 I2", "Action", [
        ("FindRelatedProducts", "", 25),
        ("AppSearch", "DEVSHOT_UPGRADE_FOUND AND NOT Installed", 400),
        ("ValidateProductID", "", 700), ("CostInitialize", "", 800), ("FileCost", "", 900),
        ("CostFinalize", "", 1000), ("MigrateFeatureStates", "", 1200),
        ("QuitOldDevshot", "DEVSHOT_UPGRADE_FOUND AND NOT Installed", 1300),
        ("InstallValidate", "", 1400), ("InstallInitialize", "", 1500),
        ("RemoveExistingProducts", "", 1501),
        ("ProcessComponents", "", 1600), ("UnpublishFeatures", "", 1800),
        ("RemoveRegistryValues", "", 2600), ("RemoveShortcuts", "", 3200), ("RemoveFiles", "", 3500),
        ("InstallFiles", "", 4000), ("CreateShortcuts", "", 4500), ("WriteRegistryValues", "", 5000),
        ("RegisterUser", "", 6000), ("RegisterProduct", "", 6100), ("PublishFeatures", "", 6300),
        ("PublishProduct", "", 6400), ("InstallFinalize", "", 6600),
        ("LaunchDevshot", "NOT Installed AND NOT REMOVE AND UILevel >= 3", 6700),
    ])
    db.table("AdminExecuteSequence", "Action Condition Sequence", "s72 S255 I2", "Action", [
        ("CostInitialize", "", 800), ("FileCost", "", 900), ("CostFinalize", "", 1000),
        ("InstallValidate", "", 1400), ("InstallInitialize", "", 1500),
        ("InstallAdminPackage", "", 3900), ("InstallFiles", "", 4000), ("InstallFinalize", "", 6600),
    ])


def build_installer(bundle: Path, release: Path, icon: Path) -> Path:
    with tempfile.TemporaryDirectory(prefix="msi-", dir=bundle.parents[1] / "build") as temporary:
        work = Path(temporary)
        catalog = _catalog(bundle)
        cabinet = _make_cabinet(bundle, work, catalog[-1])
        staged = work / "Devshot.msi"
        db = _MsiDatabase(staged, work)
        try:
            db.write_summary()
            _write_tables(db, catalog, _guid(uuid.uuid5(_UPGRADE_ID, __version__)))
            db.add_stream("_Streams", "Data", _CABINET, cabinet)
            db.add_stream("Icon", "Data", "Devshot.exe", icon)
            db.commit()
        finally:
            db.close()
        path = release / f"Devshot-{__version__}-windows-x64-Setup.msi"
        staged.replace(path)
    with path.open("rb") as installer:
        digest = hashlib.sha256()
        for chunk in iter(lambda: installer.read(1024 * 1024), b""):
            digest.update(chunk)
    path.with_suffix(".msi.sha256").write_text(f"{digest.hexdigest()}  {path.name}\n", encoding="utf-8")
    print(f"Built per-user Windows installer: {path}")
    return path


if __name__ == "__main__":
    build_installer(ROOT / "dist" / "Devshot", ROOT / "release", ROOT / "build" / "Devshot.ico")
