#!/usr/bin/env bash
set -euo pipefail

echo "=========================================="
echo "  Installing Vortex Browser (Nixel OS)    "
echo "=========================================="

chmod +x bin/vortex

makepkg -si --noconfirm

echo "Updating desktop & icon caches..."
sudo update-desktop-database /usr/share/applications || true
sudo gtk-update-icon-cache -f /usr/share/icons/hicolor || true

echo "Vortex Browser installed! Launch with: vortex"
