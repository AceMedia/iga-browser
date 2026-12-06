#!/usr/bin/env bash
set -euo pipefail

base_image=${1:?Pass a distribution image}
docker build --build-arg "BASE_IMAGE=$base_image" --tag iga-x11 - <<'EOF'
ARG BASE_IMAGE
FROM ${BASE_IMAGE}
RUN apt-get update -qq && apt-get install -y --no-install-recommends \
    xvfb xauth fonts-dejavu-core libasound2t64 libdbus-1-3 libegl1 libffi8 libfontconfig1 \
    libgbm1 libgcc-s1 libgl1 libgl1-mesa-dri libglib2.0-0t64 libnss3 libstdc++6 libx11-xcb1 \
    libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-render-util0 \
    libxcb-shape0 libxcb-xinerama0 libxkbcommon-x11-0 libzstd1 && rm -rf /var/lib/apt/lists/*
EOF

# Allow Chromium to create its own sandbox namespaces. The browser runs as the runner UID
# with no network access beyond the container's loopback interface.
docker run --rm --network none --user "$(id -u):$(id -g)" --shm-size=256m \
  --security-opt seccomp=unconfined --security-opt apparmor=unconfined \
  --mount "type=bind,source=$PWD/dist/IGA-linux-x64.tar.gz,target=/bundle.tar.gz,readonly" \
  iga-x11 sh -eu -c '
    grep -E "^(PRETTY_NAME|VERSION_ID)=" /etc/os-release
    export HOME="$(mktemp -d)"
    tar -xzf /bundle.tar.gz -C "$HOME"
    if ! QT_QPA_PLATFORM=xcb IGA_SMOKE_CHECK_PAINT=1 xvfb-run -a \
        -s "-screen 0 1280x800x24" "$HOME/IGA/IGA" --smoke-test; then
      internal="$HOME/IGA/_internal"
      LD_LIBRARY_PATH="$internal" ldd "$internal/PyQt6/Qt6/plugins/platforms/libqxcb.so"
      exit 1
    fi
  '
