#!/usr/bin/env bash
set -euo pipefail

ROOTFS="${HONEYGAIN_ROOTFS:-$HOME/projects/honeygain-termux/rootfs}"
INSTALL_BIN="${HONEYGAIN_BIN_DIR:-$HOME/.local/bin}/honeygain"

echo "This will remove:"
echo "  - $INSTALL_BIN"
echo "  - $ROOTFS"

if [[ "${1:-}" != "--yes" && "${1:-}" != "-y" ]]; then
  read -r -p "Continue? [y/N] " REPLY
  if [[ ! "$REPLY" =~ ^[Yy]$ ]]; then
    echo "Cancelled."
    exit 0
  fi
fi

rm -f "$INSTALL_BIN"
rm -rf "$ROOTFS"
echo "Removed Honeygain Termux rootfs and launcher."
