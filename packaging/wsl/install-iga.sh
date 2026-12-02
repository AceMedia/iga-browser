#!/bin/sh
set -eu

revision=a35d3c8d10837ba93a47476b8028b0eba2ccf524
data_dir="${XDG_DATA_HOME:-$HOME/.local/share}/iga-wsl"
bindir="$HOME/.local/bin"
dest="$data_dir/$(printf '%.7s' "$revision")"
launcher="$bindir/iga-browser"

mkdir -p "$data_dir" "$bindir"
exec 9>"$data_dir/.install.lock"
if ! flock -n 9; then
    printf 'An IGA installation is already running.\n' >&2
    exit 1
fi

previous=
if [ -e "$launcher" ] || [ -L "$launcher" ]; then
    previous=$(readlink "$launcher" || true)
    case "$previous" in
        "$data_dir"/[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]/bin/iga-browser) ;;
        *) printf 'An IGA command already exists at %s\n' "$launcher" >&2; exit 1 ;;
    esac
fi

if [ "$previous" = "$dest/bin/iga-browser" ] && [ -x "$launcher" ]; then
    printf 'IGA is already installed at %s\n' "$launcher"
    exit 0
fi
if [ -e "$dest" ] || [ -L "$dest" ]; then
    printf 'The target already exists: %s\n' "$dest" >&2
    exit 1
fi

scratch=$(mktemp -d)
swap=
installed=false
cleanup() {
    rm -rf -- "$scratch"
    if [ -n "$swap" ]; then rm -rf -- "$swap"; fi
    if [ "$installed" = false ] && [ "$(readlink "$launcher" || true)" != "$dest/bin/iga-browser" ]; then
        rm -rf -- "$dest"
    fi
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM

python3 -m venv "$dest"
curl -fsSL "https://codeload.github.com/AceMedia/iga-browser/tar.gz/$revision" -o "$scratch/source.tar.gz"
tar -xzf "$scratch/source.tar.gz" -C "$scratch"
"$dest/bin/python" -m pip install "$scratch/iga-browser-$revision"
"$dest/bin/python" -c 'from PyQt6 import QtWebEngineWidgets'
test -x "$dest/bin/iga-browser"

if [ -z "$previous" ]; then
    ln -s "$dest/bin/iga-browser" "$launcher"
else
    swap=$(mktemp -d "$bindir/.iga-switch.XXXXXXXX")
    ln -s "$dest/bin/iga-browser" "$swap/iga-browser"
    if [ "$(readlink "$launcher" || true)" != "$previous" ]; then
        printf 'The existing IGA command changed during installation.\n' >&2
        exit 1
    fi
    mv -Tf "$swap/iga-browser" "$launcher"
fi
installed=true
printf 'Installed Linux IGA. In WSLg run %s\n' "$launcher"
