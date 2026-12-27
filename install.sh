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
command -v proot >/dev/null 2>&1 || MISSING+=("proot")
# The Termux package is "python" (it provides the python3 command)
command -v python3 >/dev/null 2>&1 || MISSING+=("python")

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

# Never overwrite a folder that isn't a previous Honeygain install
ROOTFS="${ROOTFS%/}"
if [[ -e "$ROOTFS" && ! -e "$ROOTFS/app/honeygain" ]]; then
  echo "Error: $ROOTFS exists but is not a Honeygain rootfs. Choose another path." >&2
  exit 1
fi
NEW_ROOTFS="$ROOTFS.new"

# Use Termux TMPDIR (never /tmp)
TMP_BASE="${TMPDIR:-${PREFIX:-/data/data/com.termux/files/usr}/tmp}"
mkdir -p "$TMP_BASE"
DL_DIR="$(mktemp -d "$TMP_BASE/honeygain-oci.XXXXXX")"
trap 'rm -rf "$DL_DIR" "$NEW_ROOTFS"' EXIT

echo "Installing honeygain/honeygain:${TAG} (linux/${ARCH})"
echo "  Rootfs:   $ROOTFS"
echo "  Launcher: $INSTALL_BIN_DIR/honeygain"
echo "  Temp dir: $DL_DIR"

python3 "$SCRIPT_DIR/extract_oci.py" \
  --repo "honeygain/honeygain" \
  --tag "$TAG" \
  --arch "$ARCH" \
  --rootfs "$NEW_ROOTFS" \
  --cache-dir "$DL_DIR"

# Ensure minimal runtime files exist inside the rootfs
mkdir -p "$NEW_ROOTFS/dev" "$NEW_ROOTFS/proc" "$NEW_ROOTFS/sys" "$NEW_ROOTFS/tmp" "$NEW_ROOTFS/etc" "$NEW_ROOTFS/app"
chmod 1777 "$NEW_ROOTFS/tmp"
chmod +x "$NEW_ROOTFS/app/honeygain"

cat > "$NEW_ROOTFS/etc/resolv.conf" <<'EOF'
nameserver 1.1.1.1
nameserver 8.8.8.8
EOF

cat > "$NEW_ROOTFS/etc/hosts" <<'EOF'
127.0.0.1 localhost
::1 localhost
EOF

# Swap in the new rootfs only after it was built successfully
[[ -x "$NEW_ROOTFS/app/honeygain" ]]
rm -rf "$ROOTFS"
mv "$NEW_ROOTFS" "$ROOTFS"
ROOTFS="$(cd "$ROOTFS" && pwd)"

# Install launcher script
mkdir -p "$INSTALL_BIN_DIR"
cp "$SCRIPT_DIR/honeygain" "$INSTALL_BIN_DIR/honeygain"
# Remember a custom rootfs location in the launcher
printf -v QUOTED '%q' "$ROOTFS"
LINE="DEFAULT_ROOTFS=$QUOTED" awk '/^DEFAULT_ROOTFS=/ {print ENVIRON["LINE"]; next} {print}' \
  "$SCRIPT_DIR/honeygain" > "$INSTALL_BIN_DIR/honeygain"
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
