#!/bin/sh
set -eu
revision=a950ec893ec93938bfb7576a128bf36a32acd024
dest="${XDG_DATA_HOME:-$HOME/.local/share}/iga-wsl/a950ec8"
launcher="$HOME/.local/bin/iga-browser"
if [ -e "$launcher" ] || [ -L "$launcher" ]; then
    if [ "$(readlink "$launcher" || true)" = "$dest/bin/iga-browser" ]; then
        printf 'IGA is already installed at %s\n' "$launcher"
        exit 0
    fi
    printf 'An IGA command already exists at %s\n' "$launcher" >&2
    exit 1
fi
if [ -e "$dest" ]; then
    printf 'The target already exists: %s\n' "$dest" >&2
    exit 1
fi
scratch=$(mktemp -d)
installed=false
cleanup() {
    rm -rf -- "$scratch"
    if [ "$installed" = false ]; then rm -rf -- "$dest"; fi
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
mkdir -p "$(dirname "$dest")" "$(dirname "$launcher")"
python3 -m venv "$dest"
curl -fsSL "https://codeload.github.com/AceMedia/iga-browser/tar.gz/$revision" -o "$scratch/source.tar.gz"
tar -xzf "$scratch/source.tar.gz" -C "$scratch"
"$dest/bin/python" -m pip install "$scratch/iga-browser-$revision"
"$dest/bin/python" -c 'from PyQt6 import QtWebEngineWidgets'
ln -s "$dest/bin/iga-browser" "$launcher"
installed=true
printf 'Installed Linux IGA. In WSLg run %s\n' "$launcher"
