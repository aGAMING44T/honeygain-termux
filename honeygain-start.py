#!/usr/bin/env python3
"""Start Honeygain for the active saved account with a live terminal status bar.

Note: The official ./honeygain Linux CLI requires email + password to share
bandwidth. Passwords are NEVER saved to disk; they are prompted securely at
start time (or passed via HONEYGAIN_PASSWORD env var for the current run only).
The saved JWT is used by the status bar to show live balance and earnings.
"""

import argparse
import getpass
import json
import os
import select
import shutil
import signal
import subprocess
import sys
import threading
import time

SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import hglib


def is_pid_alive(pid):
    if not pid or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def load_pid_info():
    if not os.path.isfile(hglib.PID_PATH):
        return None
    try:
        with open(hglib.PID_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not is_pid_alive(data.get("pid")):
            return None
        return data
    except (ValueError, OSError):
        return None


def save_pid_info(pid, account, device, log_path, started_at):
    hglib.ensure_config_dir()
    with open(hglib.PID_PATH, "w", encoding="utf-8") as f:
        json.dump(
            {
                "pid": pid,
                "account": account,
                "device": device,
                "log_path": log_path,
                "started_at": started_at,
            },
            f,
            indent=2,
        )
    try:
        os.chmod(hglib.PID_PATH, 0o600)
    except OSError:
        pass


def clear_pid_info():
    try:
        if os.path.isfile(hglib.PID_PATH):
            os.unlink(hglib.PID_PATH)
    except OSError:
        pass


def find_honeygain_bin():
    for candidate in (
        shutil.which("honeygain"),
        os.path.expanduser("~/.local/bin/honeygain"),
        os.path.join(SCRIPT_DIR, "honeygain"),
    ):
        if candidate and os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


def fmt_uptime(seconds):
    s = max(0, int(seconds))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{sec:02d}"


def build_status_line(state, account, device, pid, uptime, stats, width=None):
    dot = "●" if state == "RUNNING" else "○"
    parts = [f"[{dot} {state}]", f"acct:{account}", f"dev:{device}", f"up:{fmt_uptime(uptime)}"]
    if pid:
        parts.append(f"pid:{pid}")

    if stats:
        bal = hglib.fmt_usd(hglib.safe_get(stats, "balances", "payout", "usd_cents"))
        today_usd = hglib.fmt_usd(hglib.safe_get(stats, "balances", "realtime", "usd_cents"))
        bw = hglib.fmt_mb(hglib.safe_get(stats, "today", "gathering", "bytes"))
        active = hglib.safe_get(stats, "user", "active_devices_count")
        parts.append(f"bal:{bal}")
        parts.append(f"today:{today_usd} ({bw})")
        if active is not None:
            parts.append(f"devs:{active}")
    else:
        parts.append("api:no-jwt/waiting")

    line = " | ".join(parts)
    if width and width > 10 and len(line) > width:
        line = line[: width - 1]
    return line


def make_api_poller(jwt, interval, stop_event, refresh_event):
    box = {"stats": None, "error": None}

    def poll():
        if not jwt:
            return
        while not stop_event.is_set():
            try:
                box["stats"] = hglib.fetch_status(jwt)
                box["error"] = None
            except hglib.HoneygainAPIError as exc:
                box["error"] = str(exc)
            refresh_event.wait(max(30, interval))
            refresh_event.clear()

    t = threading.Thread(target=poll, daemon=True)
    t.start()
    return box


def terminate_process(pid):
    try:
        os.killpg(os.getpgid(pid), signal.SIGTERM)
    except OSError:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    for _ in range(20):
        if not is_pid_alive(pid):
            return
        time.sleep(0.25)
    if is_pid_alive(pid):
        try:
            os.killpg(os.getpgid(pid), signal.SIGKILL)
        except OSError:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass


def stop_running(info):
    pid = info["pid"]
    print(f"Stopping Honeygain (pid:{pid}, account:{info.get('account')})...")
    terminate_process(pid)
    clear_pid_info()
    print("Stopped.")


def tail_log(log_path, lines=10):
    if not log_path or not os.path.isfile(log_path):
        print("No log file found.")
        return
    with open(log_path, "r", encoding="utf-8", errors="replace") as f:
        content = f.readlines()[-lines:]
    print(f"--- Last {len(content)} lines of {log_path} ---")
    for row in content:
        print(row, end="" if row.endswith("\n") else "\n")
    print("-" * 40)


def read_command_nonblocking():
    """Return a trimmed lowercase line if stdin has input ready, else None."""
    if not sys.stdin.isatty():
        return None
    try:
        ready, _, _ = select.select([sys.stdin], [], [], 0)
    except (OSError, ValueError):
        return None
    if not ready:
        return None
    line = sys.stdin.readline()
    if not line:
        return "q"
    return line.strip().lower()


def render_live_bar(pid, account, device, jwt, started_at, refresh_interval, log_path, proc=None):
    stop_event = threading.Event()
    refresh_event = threading.Event()
    box = make_api_poller(jwt, refresh_interval, stop_event, refresh_event)
    is_tty = sys.stdout.isatty()

    print(f"Honeygain started for '{account}' (device: {device}, pid: {pid})")
    print(f"Log file: {log_path}")
    if proc:
        print("Controls: type 'q'+Enter (or Ctrl+C) to STOP | 'r'+Enter refresh | 'l'+Enter logs")
        print("          Or run 'honeygain-stop' from another terminal.\n")
    else:
        print("Controls: type 'q'+Enter (or Ctrl+C) to leave bar | 's'+Enter STOP | 'r'+Enter refresh | 'l'+Enter logs\n")

    user_requested_stop = False
    try:
        while True:
            alive = (proc.poll() is None) if proc else is_pid_alive(pid)
            state = "RUNNING" if alive else "STOPPED"
            cols = shutil.get_terminal_size((100, 24)).columns if is_tty else None
            line = build_status_line(
                state, account, device, pid, time.time() - started_at, box["stats"], width=cols
            )
            if is_tty:
                sys.stdout.write("\r\033[2K" + line)
                sys.stdout.flush()
            else:
                print(line, flush=True)

            if not alive:
                break

            cmd = read_command_nonblocking()
            if cmd in ("q", "quit", "exit"):
                if is_tty:
                    print()
                user_requested_stop = bool(proc)
                break
            elif cmd == "s" and not proc:
                if is_tty:
                    print()
                user_requested_stop = True
                break
            elif cmd == "r":
                if is_tty:
                    print("\nRefreshing status...")
                refresh_event.set()
            elif cmd == "l":
                if is_tty:
                    print()
                tail_log(log_path)

            time.sleep(1 if is_tty else 10)
    except KeyboardInterrupt:
        if is_tty:
            print()
        user_requested_stop = bool(proc)
    finally:
        stop_event.set()
        refresh_event.set()
        if is_tty:
            print()

    if user_requested_stop:
        print("Stopping Honeygain...")
        terminate_process(pid)
        clear_pid_info()
        print("Stopped.")
        return 0

    if proc:
        clear_pid_info()
        print(f"Honeygain exited with code {proc.returncode}. Check log: {log_path}")
        return proc.returncode or 0
    return 0


def main():
    parser = argparse.ArgumentParser(
        description="Start Honeygain for the active saved account with a live status bar."
    )
    parser.add_argument("--account", help="Use a specific saved account instead of the active one")
    parser.add_argument("--device", help="Override device name")
    parser.add_argument("--bg", action="store_true", help="Run in background and print initial status bar")
    parser.add_argument("--status", action="store_true", help="Attach status bar to the running instance")
    parser.add_argument("--stop", action="store_true", help="Stop the running Honeygain instance")
    parser.add_argument("--refresh", type=int, default=180, help="API poll interval in seconds (default: 180)")
    parser.add_argument("--yes", "-y", action="store_true", help="Skip Terms of Use confirmation prompt")
    parser.add_argument("--store", default=hglib.ACCOUNTS_PATH, help="Path to accounts JSON file")
    args = parser.parse_args()

    running = load_pid_info()

    if args.stop:
        if not running:
            clear_pid_info()
            print("Honeygain is not currently running (tracked by honeygain-start).")
            return 0
        stop_running(running)
        return 0

    if args.status:
        if not running:
            clear_pid_info()
            print("Honeygain is not currently running.")
            return 1
        store = hglib.load_store(args.store)
        _, acct = hglib.get_account(store, running.get("account"))
        jwt = (acct or {}).get("jwt") or ""
        return render_live_bar(
            running["pid"],
            running.get("account", "?"),
            running.get("device", "?"),
            jwt,
            running.get("started_at", time.time()),
            args.refresh,
            running.get("log_path", ""),
            proc=None,
        )

    if running:
        print(
            f"Honeygain is already running (account:{running.get('account')}, pid:{running['pid']})."
        )
        print("Use 'honeygain-stop' to stop it, or 'honeygain-start --status' to view status bar.")
        return 1

    store = hglib.load_store(args.store)
    name, acct = hglib.get_account(store, args.account)
    if not acct:
        print("No active account configured.", file=sys.stderr)
        print("Add one with: honeygain-account add <name>", file=sys.stderr)
        return 1

    email = (acct.get("email") or "").strip()
    if not email:
        if not sys.stdin.isatty():
            print(f"Error: account '{name}' has no email saved.", file=sys.stderr)
            return 1
        email = input(f"Email for account '{name}': ").strip()
        if not email:
            print("Error: email is required to start Honeygain.", file=sys.stderr)
            return 1
        acct["email"] = email
        hglib.save_store(store, args.store)

    password = os.environ.get("HONEYGAIN_PASSWORD", "")
    if not password:
        if not sys.stdin.isatty():
            print(
                f"Error: set HONEYGAIN_PASSWORD or run interactively (passwords are not saved to disk).",
                file=sys.stderr,
            )
            return 1
        password = getpass.getpass(f"Password for '{name}' ({email}): ")
        if not password:
            print("Error: password is required.", file=sys.stderr)
            return 1

    hg_bin = find_honeygain_bin()
    if not hg_bin:
        print("Error: 'honeygain' launcher not found. Run ./install.sh first.", file=sys.stderr)
        return 1

    if not args.yes and sys.stdin.isatty():
        print(f"Starting Honeygain as account '{name}' ({email}) accepts Honeygain's Terms of Use.")
        print("View them anytime with: honeygain -tou-get")
        ans = input("Continue and start Honeygain? [Y/n] ").strip().lower()
        if ans in ("n", "no"):
            print("Cancelled.")
            return 0

    device = (args.device or acct.get("device") or f"termux-{name}").strip()
    jwt = (acct.get("jwt") or "").strip()
    hglib.ensure_config_dir()
    log_path = os.path.join(hglib.CONFIG_DIR, f"honeygain-{name}.log")
    log_file = open(log_path, "a", encoding="utf-8")

    cmd = [hg_bin, "-tou-accept", "-email", email, "-pass", password, "-device", device]
    started_at = time.time()
    proc = subprocess.Popen(
        cmd,
        stdout=log_file,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        start_new_session=True,
    )
    save_pid_info(proc.pid, name, device, log_path, started_at)

    if args.bg:
        stats = None
        if jwt:
            try:
                stats = hglib.fetch_status(jwt)
            except hglib.HoneygainAPIError:
                pass
        line = build_status_line("RUNNING", name, device, proc.pid, 0, stats)
        print(line)
        print(f"Running in background. Log: {log_path}")
        print("View live bar: honeygain-start --status | Stop: honeygain-stop")
        return 0

    return render_live_bar(
        proc.pid, name, device, jwt, started_at, args.refresh, log_path, proc=proc
    )


if __name__ == "__main__":
    raise SystemExit(main())
