#!/bin/bash
# Run once on a freshly flashed Jetson Orin (JetPack 6), as your normal user:
#   bash host/jetson_setup.sh
# Keeps the host minimal: Docker + udev + power mode. Everything else lives in the image.
set -euo pipefail

echo "== Docker =="
if ! command -v docker >/dev/null; then
    curl -fsSL https://get.docker.com | sh
fi
sudo usermod -aG docker "$USER"

echo "== RealSense USB: no autosuspend (avoids dropped frames / 'device disconnected') =="
sudo tee /etc/udev/rules.d/99-realsense-power.rules >/dev/null <<'EOF'
ACTION=="add", SUBSYSTEM=="usb", ATTR{idVendor}=="8086", TEST=="power/control", ATTR{power/control}="on"
EOF
sudo udevadm control --reload-rules && sudo udevadm trigger

echo "== Bigger network buffers for point clouds over DDS =="
sudo tee /etc/sysctl.d/60-ros-net.conf >/dev/null <<'EOF'
net.core.rmem_max=2147483647
net.core.rmem_default=8388608
net.core.wmem_max=2147483647
EOF
sudo sysctl --system >/dev/null

echo "== Max performance power mode =="
sudo nvpmodel -m 0 || true

echo
echo "Done. Log out and back in (docker group), then from the repo folder:"
echo "  docker compose up -d --build"
