# honeygain-termux

Run the official [`honeygain/honeygain`](https://hub.docker.com/r/honeygain/honeygain) Linux CLI (`linux/arm64` Debian Trixie glibc image) inside **Termux on Android** using `proot` — **no Docker daemon and no root required**.

> **Note:** This repository does **not** bundle any proprietary Honeygain binaries or Debian packages. `install.sh` fetches the official OCI image layers directly from Docker Hub and verifies each layer's SHA-256 digest before extracting.

## Requirements

- Android device running Termux (`aarch64`/`arm64`, or `arm`, `amd64`, `386`)
- Termux packages: `proot` and `python3` (`install.sh` can prompt to install them)
- ~150 MB free storage (image downloads ~39 MB compressed, ~127 MB extracted)

## Install

```bash
chmod +x install.sh extract_oci.py honeygain uninstall.sh
./install.sh
```

By default, this installs:
- Rootfs: `$HOME/projects/honeygain-termux/rootfs`
- Launcher: `$HOME/.local/bin/honeygain`

### Optional environment variables

| Variable | Default | Description |
| --- | --- | --- |
| `HONEYGAIN_TAG` | `latest` | Docker image tag (e.g. `0.9.0`) |
| `HONEYGAIN_ARCH` | auto-detected | Target architecture (`arm64`, `arm`, `amd64`, `386`) |
| `HONEYGAIN_ROOTFS` | `$HOME/projects/honeygain-termux/rootfs` | Rootfs install location |
| `HONEYGAIN_BIN_DIR` | `$HOME/.local/bin` | Directory for the `honeygain` launcher |
| `AUTO_INSTALL_DEPS` | `0` | Set to `1` to install missing `proot`/`python3` via `pkg` without prompting |

## Usage

Check version and flags:

```bash
honeygain -version
honeygain -h
```

Read the Terms of Use:

```bash
honeygain -tou-get
```

Start Honeygain with your account credentials:

```bash
honeygain -tou-accept -email "YOUR_EMAIL" -pass "YOUR_PASSWORD" -device "termux-device"
```

> If `honeygain` is not found, add `$HOME/.local/bin` to your `PATH`:
> ```bash
> export PATH="$HOME/.local/bin:$PATH"
> ```

## How it works

1. `extract_oci.py` authenticates anonymously with Docker Hub, selects the matching `linux/<arch>` manifest (e.g., `linux/arm64`), downloads each OCI layer, verifies its SHA-256 digest, handles `.wh.*` whiteouts, skips device nodes/FIFOs, and converts hard links to copies (Android SELinux blocks `link()`).
2. `install.sh` configures `etc/resolv.conf` (`1.1.1.1`, `8.8.8.8`), `etc/hosts`, ensures `tmp/` permissions (`1777`), and copies the `honeygain` launcher into `$HOME/.local/bin`.
3. `honeygain` runs `./honeygain` inside `proot --link2symlink -0` with `env -i` and `PROOT_TMP_DIR="$TMPDIR"` so Termux's `LD_PRELOAD` does not conflict with Debian's glibc dynamic loader.

## Update

Re-run `./install.sh` to fetch and verify the latest image tag.

## Uninstall

```bash
./uninstall.sh
```

(Pass `-y` to skip the confirmation prompt.)

## Disclaimer

This project only provides wrapper scripts to run the official public `honeygain/honeygain` container image inside Termux. Honeygain and its binaries are the property of their respective owners. Review Honeygain's Terms of Use (`honeygain -tou-get`) before running. Using bandwidth-sharing software may increase data usage and affect battery life.
