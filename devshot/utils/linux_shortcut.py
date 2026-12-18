"""Bind Ctrl+Alt+S to Devshot in GNOME, the way the Keyboard settings page does.

GNOME stores custom shortcuts as relocatable gsettings under
org.gnome.settings-daemon.plugins.media-keys. Devshot writes its own entry at a
fixed path and only ever adds or removes that path from the list, so shortcuts
the user created themselves are never touched.
"""

import ast
import os
import shutil
import subprocess

BINDING = "<Control><Alt>s"
LABEL = "Ctrl+Alt+S"
_NAME = "Devshot capture"
_LIST_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys"
_ENTRY_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding"
_PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/devshot/"
# Built-in shortcut schemas that could already use the same keys.
_BUILTIN_SCHEMAS = (
    "org.gnome.desktop.wm.keybindings",
    "org.gnome.shell.keybindings",
    "org.gnome.mutter.keybindings",
    "org.gnome.mutter.wayland.keybindings",
    _LIST_SCHEMA,
)
_MODIFIERS = {"control": "ctrl", "primary": "ctrl", "ctrl": "ctrl", "alt": "alt", "mod1": "alt",
              "shift": "shift", "super": "super", "mod4": "super", "meta": "meta"}


def _gsettings(*args: str) -> str:
    result = subprocess.run(["gsettings", *args], capture_output=True, text=True, timeout=5, check=True)
    return result.stdout.strip()


def _parse(value: str):
    """Parse the GVariant text gsettings prints for strings and string arrays."""
    if value.startswith("@as "):
        value = value[4:]
    try:
        return ast.literal_eval(value)
    except (SyntaxError, ValueError):
        return None


def _quote(value: str) -> str:
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _normalize(accelerator: str) -> tuple[frozenset[str], str]:
    modifiers, rest = set(), accelerator.strip()
    while rest.startswith("<") and ">" in rest:
        name, rest = rest[1:].split(">", 1)
        modifiers.add(_MODIFIERS.get(name.lower(), name.lower()))
    return frozenset(modifiers), rest.lower()


def available() -> bool:
    """True on GNOME (including Ubuntu's session) with gsettings present."""
    desktops = os.environ.get("XDG_CURRENT_DESKTOP", "").lower().split(":")
    if "gnome" not in desktops or shutil.which("gsettings") is None:
        return False
    try:
        return _LIST_SCHEMA in _gsettings("list-schemas").splitlines()
    except (OSError, subprocess.SubprocessError):
        return False


def _custom_paths() -> list[str]:
    paths = _parse(_gsettings("get", _LIST_SCHEMA, "custom-keybindings"))
    return [path for path in paths or [] if isinstance(path, str)]


def _entry(path: str, key: str) -> str:
    value = _parse(_gsettings("get", f"{_ENTRY_SCHEMA}:{path}", key))
    return value if isinstance(value, str) else ""


def is_bound(command: str) -> bool:
    """True if Devshot's entry is active with this command and key."""
    try:
        return (_PATH in _custom_paths() and _entry(_PATH, "command") == command
                and _normalize(_entry(_PATH, "binding")) == _normalize(BINDING))
    except (OSError, subprocess.SubprocessError):
        return False


def conflict() -> str | None:
    """Name the shortcut that already uses Ctrl+Alt+S, if any."""
    wanted = _normalize(BINDING)
    for path in _custom_paths():
        if path != _PATH and _normalize(_entry(path, "binding")) == wanted:
            return f"the custom shortcut “{_entry(path, 'name') or path}”"
    for schema in _BUILTIN_SCHEMAS:
        try:
            listing = _gsettings("list-recursively", schema)
        except subprocess.CalledProcessError:
            continue  # Schema not installed on this desktop.
        for line in listing.splitlines():
            parts = line.split(" ", 2)
            if len(parts) != 3:
                continue
            value = _parse(parts[2])
            values = value if isinstance(value, list) else [value]
            if any(isinstance(item, str) and item and _normalize(item) == wanted for item in values):
                return f"GNOME’s “{parts[1]}” shortcut"
    return None


def bind(command: str) -> None:
    """Create or update Devshot's shortcut. Raises OSError on failure."""
    try:
        entry = f"{_ENTRY_SCHEMA}:{_PATH}"
        _gsettings("set", entry, "name", _quote(_NAME))
        _gsettings("set", entry, "command", _quote(command))
        _gsettings("set", entry, "binding", _quote(BINDING))
        paths = _custom_paths()
        if _PATH not in paths:
            _gsettings("set", _LIST_SCHEMA, "custom-keybindings",
                       "[" + ", ".join(_quote(path) for path in paths + [_PATH]) + "]")
    except (OSError, subprocess.SubprocessError) as exc:
        raise OSError(f"Could not set up the {LABEL} shortcut: {exc}") from exc


def unbind(command: str) -> None:
    """Remove Devshot's entry if it still runs this Devshot; ignore failures."""
    try:
        if _entry(_PATH, "command") != command:
            return
        paths = [path for path in _custom_paths() if path != _PATH]
        _gsettings("set", _LIST_SCHEMA, "custom-keybindings",
                   "[" + ", ".join(_quote(path) for path in paths) + "]" if paths else "@as []")
        for key in ("name", "command", "binding"):
            _gsettings("reset", f"{_ENTRY_SCHEMA}:{_PATH}", key)
    except (OSError, subprocess.SubprocessError):
        pass
