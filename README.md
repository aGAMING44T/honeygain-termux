# honeygain-termux

Run the official [Honeygain](https://hub.docker.com/r/honeygain/honeygain) Linux client in **Termux on Android** using `proot`. No root or Docker needed.

> Unofficial project, not affiliated with Honeygain. Check Honeygain's Terms of Use first; your account is your responsibility.

## Requirements

- Android with Termux
- CPU: `arm64`, `arm`, `amd64` or `386` (if the image provides it)
- About 300 MB free space (an update keeps the old copy until the new one is ready)

## Quick start

```bash
pkg update && pkg install -y git proot python
git clone https://github.com/aGAMING44T/honeygain-termux
cd honeygain-termux
bash install.sh
export PATH="$HOME/.local/bin:$PATH"
```

To keep the `PATH` change after restarting Termux:

```bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc
```

## Usage

```bash
honeygain -tou-get    # read the Terms of Use
honeygain -tou-accept -email "YOUR_EMAIL" -pass "YOUR_PASSWORD" -device "termux-device"
```

Press `Ctrl+C` to stop. To reduce the chance of Android suspending it, run `termux-wake-lock` first (`termux-wake-unlock` to release).

**Password safety:** the password is saved in shell history and visible in the process list. Use a unique password.

## Multiple accounts (`honeygain-account`)

Save multiple Honeygain accounts locally at `~/.config/honeygain-termux/accounts.json` (`0600` permissions) and switch between them anytime. Passwords are **never saved to disk** — only `email`, `jwt`, and `device`.

```bash
honeygain-account add main
honeygain-account add second --token "YOUR_JWT" --email "second@example.com" --device "termux-2"
honeygain-account list         # * = active account
honeygain-account use second   # switch active account
honeygain-account current
honeygain-account refresh second
honeygain-account remove second
```

## Start & stop with live status bar (`honeygain-start` / `honeygain-stop`)

```bash
honeygain-start              # foreground with live status bar
honeygain-start --bg         # run in background
honeygain-start --status     # attach live status bar to background process
honeygain-stop               # stop running Honeygain (or honeygain-start --stop)
honeygain-start --account second --refresh 180
```

Interactive controls while the status bar is open:
- `q` + Enter (or `Ctrl+C`) — stop and exit (foreground) or detach (`--status`)
- `s` + Enter — stop the background process (`--status` mode)
- `r` + Enter — refresh API stats immediately
- `l` + Enter — show last 10 log lines

## Check account status (`honeygain-status`)

Read-only balance, today's earnings, bandwidth, and device checker using the saved JWT (zero extra dependencies):

```bash
honeygain-status
honeygain-status --account second
honeygain-status --token "YOUR_JWT"
honeygain-status --json
```

## Update

```bash
git pull
bash install.sh
```

## Uninstall

```bash
bash uninstall.sh      # add -y to skip the prompt
```

## Options

Set these before `install.sh`, for example `HONEYGAIN_TAG=0.9.0 bash install.sh`.

| Variable | Default | Description |
| --- | --- | --- |
| `HONEYGAIN_TAG` | `latest` | Image version |
| `HONEYGAIN_ARCH` | auto | `arm64`, `arm`, `amd64`, `386` |
| `HONEYGAIN_ROOTFS` | `~/projects/honeygain-termux/rootfs` | Install location (use the same value when uninstalling) |
| `HONEYGAIN_BIN_DIR` | `~/.local/bin` | Launcher location (use the same value when uninstalling) |
| `AUTO_INSTALL_DEPS` | `0` | `1` installs missing packages without asking |

## Troubleshooting

| Problem | Fix |
| --- | --- |
| `honeygain: command not found` | Run the `export PATH` line above |
| `rootfs not found` | Run `bash install.sh` again |
| `No linux/... manifest found` | The image has no build for your CPU or tag |
| Download fails | Check your connection and retry |

## How it works

`install.sh` downloads the official image from Docker Hub, verifies each layer's SHA-256 digest, and unpacks it into a local folder. The `honeygain` launcher runs it with `proot`. This repository includes no Honeygain binaries.

## License

MIT (covers these scripts only). Bandwidth sharing uses mobile data and battery.
