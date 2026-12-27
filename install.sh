#!/usr/bin/env bash
set -euo pipefail

# Official Honeygain Docker Hub image (uses linux/arm64 by default on aarch64)
TAG="${HONEYGAIN_TAG:-latest}"
ARCH="${HONEYGAIN_ARCH:-}"
ROOTFS="${HONEYGAIN_ROOTFS:-$HOME/projects/honeygain-termux/rootfs}"
INSTALL_BIN_DIR="${HONEYGAIN_BIN_DIR:-$HOME/.local/bin}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ -z "$ARCH" ]]; then
  case "$(uname -m)" in
    aarch64|arm64) ARCH="arm64" ;;
    armv7l|armhf)  ARCH="arm" ;;
    x86_64|amd64)  ARCH="amd64" ;;
    i386|i686)     ARCH="386" ;;
    *)
      echo "Unsupported architecture: $(uname -m)" >&2
      echo "Set HONEYGAIN_ARCH manually (e.g. arm64, arm, amd64, 386)." >&2
      exit 1
      ;;
  esac
fi

# Check required tools
MISSING=()
for cmd in proot python3; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    MISSING+=("$cmd")
  fi
done

if (( ${#MISSING[@]} > 0 )); then
  echo "Missing required Termux packages: ${MISSING[*]}"
  echo "Install them with:"
  echo "  pkg install -y ${MISSING[*]}"
  if [[ "${AUTO_INSTALL_DEPS:-0}" == "1" ]]; then
    pkg install -y "${MISSING[@]}"
  else
    read -r -p "Install them now with pkg? [y/N] " REPLY
    if [[ "$REPLY" =~ ^[Yy]$ ]]; then
      pkg install -y "${MISSING[@]}"
    else
      echo "Aborted. Please install ${MISSING[*]} and re-run ./install.sh." >&2
      exit 1
    fi
  fi
fi

# Use Termux TMPDIR (never /tmp)
TMP_BASE="${TMPDIR:-${PREFIX:-/data/data/com.termux/files/usr}/tmp}"
mkdir -p "$TMP_BASE"
DL_DIR="$(mktemp -d "$TMP_BASE/honeygain-oci.XXXXXX")"
trap 'rm -rf "$DL_DIR"' EXIT

echo "Installing honeygain/honeygain:${TAG} (linux/${ARCH})"
echo "  Rootfs:   $ROOTFS"
echo "  Launcher: $INSTALL_BIN_DIR/honeygain"
echo "  Temp dir: $DL_DIR"

python3 "$SCRIPT_DIR/extract_oci.py" \
  --repo "honeygain/honeygain" \
  --tag "$TAG" \
  --arch "$ARCH" \
  --rootfs "$ROOTFS" \
  --cache-dir "$DL_DIR"

# Ensure minimal runtime files exist inside the rootfs
mkdir -p "$ROOTFS/dev" "$ROOTFS/proc" "$ROOTFS/sys" "$ROOTFS/tmp" "$ROOTFS/etc" "$ROOTFS/app"
chmod 1777 "$ROOTFS/tmp"
chmod +x "$ROOTFS/app/honeygain"

cat > "$ROOTFS/etc/resolv.conf" <<'EOF'
nameserver 1.1.1.1
nameserver 8.8.8.8
EOF

cat > "$ROOTFS/etc/hosts" <<'EOF'
127.0.0.1 localhost
::1 localhost
EOF

# Install launcher script
mkdir -p "$INSTALL_BIN_DIR"
cp "$SCRIPT_DIR/honeygain" "$INSTALL_BIN_DIR/honeygain"
chmod +x "$INSTALL_BIN_DIR/honeygain"

echo ""
echo "Verifying installation..."
HONEYGAIN_ROOTFS="$ROOTFS" "$INSTALL_BIN_DIR/honeygain" -version

echo ""
echo "Done!"
if ! command -v honeygain >/dev/null 2>&1 || [[ "$(command -v honeygain)" != "$INSTALL_BIN_DIR/honeygain" ]]; then
  echo "NOTE: Add $INSTALL_BIN_DIR to your PATH to run 'honeygain' directly:"
  echo "  export PATH=\"$INSTALL_BIN_DIR:\$PATH\""
fi
echo ""
echo "Next steps:"
echo "  1. Read Terms of Use:  honeygain -tou-get"
echo "  2. Start Honeygain:    honeygain -tou-accept -email \"YOUR_EMAIL\" -pass \"YOUR_PASSWORD\" -device \"termux-device\""
