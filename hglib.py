#!/usr/bin/env python3
"""Shared stdlib helpers for honeygain-termux account storage and API calls."""

import json
import os
import tempfile
import urllib.error
import urllib.request

BASE_URL = "https://dashboard.honeygain.com/api/v{version}"
USER_AGENT = "Mozilla/5.0 (X11; Linux aarch64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"

CONFIG_DIR = os.path.join(
    os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config")),
    "honeygain-termux",
)
ACCOUNTS_PATH = os.path.join(CONFIG_DIR, "accounts.json")
LEGACY_TOKEN_PATH = os.path.join(CONFIG_DIR, "token")
PID_PATH = os.path.join(CONFIG_DIR, "honeygain.pid")


class HoneygainAPIError(RuntimeError):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def ensure_config_dir(path=CONFIG_DIR):
    os.makedirs(path, mode=0o700, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass


def load_store(path=ACCOUNTS_PATH):
    """Load accounts store JSON; migrate legacy token file if needed."""
    if os.path.isfile(path):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            data = {}
        data.setdefault("active", None)
        data.setdefault("accounts", {})
        if not isinstance(data["accounts"], dict):
            data["accounts"] = {}
        # Strip any legacy plaintext password fields if present
        cleaned = False
        for acct in data["accounts"].values():
            if isinstance(acct, dict) and "password" in acct:
                acct.pop("password", None)
                cleaned = True
        if cleaned:
            save_store(data, path)
        return data

    # One-time read-only compatibility with old single-token file
    store = {"active": None, "accounts": {}}
    if path == ACCOUNTS_PATH and os.path.isfile(LEGACY_TOKEN_PATH):
        with open(LEGACY_TOKEN_PATH, "r", encoding="utf-8") as f:
            tok = f.read().strip()
        if tok:
            store["active"] = "default"
            store["accounts"]["default"] = {
                "email": "",
                "jwt": tok,
                "device": "termux-device",
            }
            save_store(store, path)
    return store


def save_store(store, path=ACCOUNTS_PATH):
    """Atomically write accounts store with strict 0600 permissions."""
    parent = os.path.dirname(os.path.abspath(path))
    ensure_config_dir(parent)
    fd, tmp_path = tempfile.mkstemp(prefix=".accounts.", dir=parent)
    try:
        os.chmod(tmp_path, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(store, f, indent=2)
            f.write("\n")
        os.replace(tmp_path, path)
        os.chmod(path, 0o600)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def get_account(store, name=None):
    target = name or store.get("active")
    if not target:
        return None, None
    acct = store.get("accounts", {}).get(target)
    if not acct:
        return target, None
    return target, acct


def api_request(method, endpoint, *, version=1, token=None, payload=None, timeout=20):
    url = BASE_URL.format(version=version) + endpoint
    headers = {
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
        "Referer": "https://dashboard.honeygain.com/",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    body = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8").strip()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace").strip()
        detail = raw
        try:
            parsed = json.loads(raw)
            detail = parsed.get("details") or parsed.get("message") or raw
        except ValueError:
            pass
        raise HoneygainAPIError(f"HTTP {exc.code}: {detail}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise HoneygainAPIError(f"Network error: {exc.reason}") from exc


def login(email, password):
    resp = api_request(
        "POST",
        "/users/tokens",
        version=1,
        payload={"email": email, "password": password},
    )
    token = (resp.get("data") or {}).get("access_token")
    if not token:
        raise HoneygainAPIError("Login succeeded but no access_token was returned.")
    return token


def unwrap_data(obj):
    if isinstance(obj, dict) and isinstance(obj.get("data"), (dict, list)):
        return obj["data"]
    return obj


def safe_get(d, *keys, default=None):
    cur = d
    for k in keys:
        if not isinstance(cur, dict):
            return default
        cur = cur.get(k)
        if cur is None:
            return default
    return cur


def fmt_usd(usd_cents):
    if usd_cents is None:
        return "N/A"
    return f"${usd_cents / 100:.2f}"


def fmt_mb(num_bytes):
    if num_bytes is None:
        return "N/A"
    return f"{num_bytes / 1_000_000:.2f} MB"


def fetch_me(token):
    return unwrap_data(api_request("GET", "/users/me", version=1, token=token))


def fetch_status(token):
    me = fetch_me(token)
    balances = unwrap_data(api_request("GET", "/users/balances", version=1, token=token))
    today = api_request("GET", "/earnings/today", version=1, token=token)

    try:
        today_jt = api_request("GET", "/jt-earnings/today", version=1, token=token)
    except HoneygainAPIError:
        today_jt = {}

    try:
        devices = unwrap_data(api_request("GET", "/devices", version=2, token=token))
        if not isinstance(devices, list):
            devices = []
    except HoneygainAPIError:
        devices = []

    return {
        "user": me,
        "balances": balances,
        "today": today,
        "today_jt": today_jt,
        "devices": devices,
    }
