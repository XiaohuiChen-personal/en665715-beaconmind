#!/usr/bin/env bash
# Build the car's Raspberry Pi Pico 2 W firmware, Build K2s (pico_fusion_k2s/), in Docker on a Linux host.
#
#   cp course-project/firmware/pico/pico_fusion_k2s/wifi_config.example.h \
#      course-project/firmware/pico/pico_fusion_k2s/wifi_config.h      # then fill in your network (never commit it)
#   bash course-project/firmware/pico/build.sh
#
# Steps: (1) build the micro-ROS builder image from micro-ros-builder/.devcontainer/Dockerfile if it is missing
# (pinned pico-sdk and micro_ros_setup commits; about 20 minutes the first time); (2) build libmicroros.a for the
# RP2350 into pico_fusion_k2s/libmicroros/ if it is missing; (3) compile the firmware with the car's flags,
# WIFI_SESSION_TOLERANCE=1 and WIFI_ROAM_MODE=1 (Build K2). Output: pico_fusion_k2s/build/pico_fusion.uf2 and its
# sha256. Flash it by holding BOOTSEL while plugging the Pico in and copying the .uf2 to the RP2350 drive.
# Expected last lines: "[100%] Built target pico_fusion", "variant: WIFI_SESSION_TOLERANCE=1 WIFI_ROAM_MODE=1", and
# the sha256 of build/pico_fusion.uf2 (the build date is compiled in, so it differs from build to build).
#
# Derived from the author's assignments/assignment8/tools/build-firmware.sh and the instructor's Module 5 host build
# (private course repository). AI-assisted: Claude Opus 5.5 via Claude Code, 2026-12-08: wrote this public version.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FW="$HERE/pico_fusion_k2s"
IMAGE="${IMAGE:-pico-microros-builder}"

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  docker build -t "$IMAGE" -f "$HERE/micro-ros-builder/.devcontainer/Dockerfile" "$HERE/micro-ros-builder"
fi
if [[ ! -f "$FW/libmicroros/libmicroros.a" ]]; then
  docker run --rm -v "$HERE:/workspace" "$IMAGE" bash -c 'bash /workspace/micro-ros-builder/build-library.sh'
fi
if [[ ! -f "$FW/wifi_config.h" ]]; then
  echo "missing $FW/wifi_config.h: copy wifi_config.example.h to wifi_config.h and fill it in" >&2
  exit 2
fi
grep -q 'ROS_AGENT_IP' "$FW/wifi_config.h" && echo "wifi_config.h present (values not printed)"

docker run --rm -v "$FW:/workspace/pico_fusion" -e PICO_SDK_PATH=/opt/pico-sdk "$IMAGE" bash -lc 'set -euo pipefail
  cd /workspace/pico_fusion
  rm -rf build
  cmake -S . -B build -DPICO_BOARD=pico2_w -DPICO_SDK_PATH=/opt/pico-sdk -DWIFI_SESSION_TOLERANCE=1 -DWIFI_ROAM_MODE=1 > /dev/null
  cmake --build build -j"$(nproc)" 2>&1 | grep -E "warning|error|Linking|Built target" || true
  test -f build/pico_fusion.uf2
  echo "variant: WIFI_SESSION_TOLERANCE=1 WIFI_ROAM_MODE=1"
  sha256sum build/pico_fusion.uf2'
