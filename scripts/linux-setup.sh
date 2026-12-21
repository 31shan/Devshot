#!/bin/sh
set -eu
if [ "$(uname -s)" != Linux ] || [ "$(uname -m)" != "@ARCH@" ]; then
    printf '%s\n' 'This Devshot setup requires Linux @ARCH@.' >&2
    exit 1
fi
if [ "$(id -u)" -eq 0 ]; then
    printf '%s\n' 'Run Devshot setup as your regular desktop user, without sudo.' >&2
    exit 1
fi

data="${XDG_DATA_HOME:-$HOME/.local/share}"
case "$data" in /*) ;; *) data="$HOME/.local/share" ;; esac
user_umask=$(umask)
umask 077  # Only for the private staging copy.
mkdir -p -- "$data"
staging=$(mktemp -d "$data/.devshot-setup.XXXXXXXX")
trap 'rm -rf -- "$staging"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
tail -n +@PAYLOAD_LINE@ -- "$0" | tar -xzf - -C "$staging"
# Devshot is launched from here; it must not inherit 077, or its screenshots become private.
umask "$user_umask"
"$staging/Devshot/Devshot" --install
exit 0
