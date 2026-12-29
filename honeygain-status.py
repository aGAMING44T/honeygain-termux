#!/usr/bin/env python3
"""Read-only Honeygain account status & balance checker for Termux/Linux.

Uses only the Python standard library (zero extra dependencies).
Works seamlessly with saved accounts from `honeygain-account` (active account
by default, or pass --account <name> to inspect any saved account).
"""

import argparse
import getpass
import json
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import hglib


def print_status(status, account_label=None):
    user = status["user"]
    balances = status["balances"]
    today = status["today"]
    today_jt = status["today_jt"]
    devices = status["devices"]

    title = f"Honeygain Account Status ({account_label})" if account_label else "Honeygain Account Status"
    print(title)
    print("=" * max(40, len(title)))
    if user.get("email"):
        print(f"Account:           {user['email']}")
    print(f"Balance:           {hglib.fmt_usd(hglib.safe_get(balances, 'payout', 'usd_cents'))}")
    min_payout = hglib.safe_get(balances, "min_payout", "usd_cents")
    if min_payout is not None:
        print(f"Min payout:        {hglib.fmt_usd(min_payout)}")
    print(f"Today's earnings:  {hglib.fmt_usd(hglib.safe_get(balances, 'realtime', 'usd_cents'))}")
    active_count = user.get("active_devices_count")
    if active_count is not None:
        print(f"Active devices:    {active_count}")

    print("\nToday (Honeygain Wallet)")
    print("-" * 40)
    print(f"Shared bandwidth:  {hglib.fmt_mb(hglib.safe_get(today, 'gathering', 'bytes'))}")
    print(f"Gathering credits: {hglib.safe_get(today, 'gathering', 'credits', default='N/A')}")
    print(f"Referral credits:  {hglib.safe_get(today, 'referral', 'credits', default='N/A')}")
    print(f"Lucky Pot credits: {hglib.safe_get(today, 'winning', 'credits', default='N/A')}")
    print(f"Total credits:     {hglib.safe_get(today, 'total', 'credits', default='N/A')}")

    jt_total = hglib.safe_get(today_jt, "total", "credits")
    if jt_total:
        print("\nToday (JumpTask Wallet)")
        print("-" * 40)
        print(f"Gathering credits: {hglib.safe_get(today_jt, 'gathering', 'credits', default='N/A')}")
        print(f"Referral credits:  {hglib.safe_get(today_jt, 'referral', 'credits', default='N/A')}")
        print(f"Lucky Pot credits: {hglib.safe_get(today_jt, 'winning', 'credits', default='N/A')}")
        print(f"Total credits:     {jt_total}")

    print(f"\nDevices ({len(devices)})")
    print("-" * 40)
    if not devices:
        print("No devices returned.")
    for dev in devices:
        name = dev.get("title") or dev.get("model") or dev.get("id") or "Unknown"
        state = dev.get("status") or "unknown"
        platform = dev.get("platform") or "?"
        version = dev.get("version") or "?"
        ip = dev.get("ip") or "?"
        traffic = hglib.fmt_mb(hglib.safe_get(dev, "stats", "total_traffic"))
        credits = hglib.safe_get(dev, "stats", "total_credits", default="N/A")
        last_active = dev.get("last_active_time") or "?"
        print(f"- {name} [{state}]")
        print(f"    Platform: {platform} v{version} | IP: {ip}")
        print(f"    Total: {traffic} / {credits} credits | Last active: {last_active}")


def resolve_token(args):
    if args.token:
        return args.token.strip(), None, False

    env_token = os.environ.get("HONEYGAIN_TOKEN", "").strip()
    if env_token:
        return env_token, None, False

    store = hglib.load_store(args.store)
    acct_name, acct = hglib.get_account(store, args.account)

    if args.account and not acct:
        raise hglib.HoneygainAPIError(f"Saved account '{args.account}' not found.")

    if acct and acct.get("jwt") and not args.login:
        return acct["jwt"], acct_name, True

    email = args.email or (acct or {}).get("email") or os.environ.get("HONEYGAIN_EMAIL", "").strip()
    password = args.password or os.environ.get("HONEYGAIN_PASSWORD", "")

    if not email:
        if not sys.stdin.isatty():
            raise hglib.HoneygainAPIError(
                "No saved account JWT found. Add one with 'honeygain-account add <name>' or pass --token."
            )
        email = input("Honeygain email: ").strip()
    if not password:
        if not sys.stdin.isatty():
            raise hglib.HoneygainAPIError("Password required with --email (or set HONEYGAIN_PASSWORD).")
        password = getpass.getpass("Honeygain password: ")

    token = hglib.login(email, password)
    if not args.no_cache:
        target = acct_name or "default"
        if target not in store["accounts"]:
            store["accounts"][target] = {
                "email": email,
                "jwt": token,
                "device": f"termux-{target}",
            }
            if not store.get("active"):
                store["active"] = target
        else:
            store["accounts"][target]["jwt"] = token
            if not store["accounts"][target].get("email"):
                store["accounts"][target]["email"] = email
        hglib.save_store(store, args.store)
        acct_name = target
    return token, acct_name, False


def main():
    parser = argparse.ArgumentParser(
        description="Read-only Honeygain balance, earnings, and device status checker."
    )
    parser.add_argument("--account", help="Saved account alias (default: active account)")
    parser.add_argument("--email", help="Honeygain account email (or HONEYGAIN_EMAIL)")
    parser.add_argument("--pass", dest="password", help="Honeygain account password (or HONEYGAIN_PASSWORD)")
    parser.add_argument("--token", help="Use an existing JWT access token (or HONEYGAIN_TOKEN)")
    parser.add_argument(
        "--store",
        default=hglib.ACCOUNTS_PATH,
        help=f"Path to accounts JSON file (default: {hglib.ACCOUNTS_PATH})",
    )
    parser.add_argument("--login", action="store_true", help="Force a fresh login and update saved JWT")
    parser.add_argument("--no-cache", action="store_true", help="Do not save the JWT token to disk")
    parser.add_argument("--json", action="store_true", help="Output raw JSON instead of formatted text")
    args = parser.parse_args()

    try:
        token, acct_name, used_cache = resolve_token(args)
        try:
            status = hglib.fetch_status(token)
        except hglib.HoneygainAPIError as exc:
            if exc.status == 401 and used_cache:
                raise hglib.HoneygainAPIError(
                    f"Saved JWT for '{acct_name}' expired or was rejected (HTTP 401). "
                    f"Run: honeygain-account refresh {acct_name}"
                ) from exc
            raise
    except hglib.HoneygainAPIError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        return 130

    if args.json:
        print(json.dumps(status, indent=2))
    else:
        print_status(status, account_label=acct_name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
