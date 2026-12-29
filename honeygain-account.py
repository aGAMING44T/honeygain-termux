#!/usr/bin/env python3
"""Manage multiple Honeygain accounts and switch active profile for Termux.

Profiles are saved locally at ~/.config/honeygain-termux/accounts.json (0600).
Passwords are never saved to disk: JWT is used for dashboard API status checks,
while the official ./honeygain CLI prompts for your password on start.
"""

import argparse
import getpass
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import hglib


def cmd_list(args):
    store = hglib.load_store(args.store)
    accounts = store["accounts"]
    active = store["active"]

    if not accounts:
        print("No accounts saved yet.")
        print("Add one with: honeygain-account add <name>")
        return 0

    print(f"Saved Honeygain accounts ({len(accounts)})")
    print("-" * 56)
    for name, info in accounts.items():
        marker = "*" if name == active else " "
        email = info.get("email") or "(email not set)"
        device = info.get("device") or "termux-device"
        jwt_state = "JWT:yes" if info.get("jwt") else "JWT:no"
        print(f" {marker} {name:<14} {email}  [dev:{device} | {jwt_state}]")
    print("\n* = active account")
    return 0


def cmd_current(args):
    store = hglib.load_store(args.store)
    name, acct = hglib.get_account(store)
    if not acct:
        print("No active account set.")
        return 1
    email = acct.get("email") or "(not set)"
    device = acct.get("device") or "termux-device"
    print(f"Active account: {name}")
    print(f"  Email:  {email}")
    print(f"  Device: {device}")
    print(f"  JWT:    {'saved' if acct.get('jwt') else 'not set'}")
    return 0


def cmd_add(args):
    store = hglib.load_store(args.store)
    name = args.name.strip()
    if not name:
        print("Error: account name cannot be empty.", file=sys.stderr)
        return 1

    email = (args.email or "").strip()
    jwt = (args.token or "").strip()
    password = args.password or ""
    device = (args.device or f"termux-{name}").strip()

    interactive = sys.stdin.isatty()
    if not jwt and not (email and password):
        if not interactive:
            print(
                "Error: pass --token (JWT) or both --email and --pass in non-interactive mode.",
                file=sys.stderr,
            )
            return 1
        print(f"Adding account '{name}'")
        print("Enter a JWT token to skip password login, or leave blank to log in with email/password.")
        jwt = input("JWT token (optional): ").strip()

    if jwt:
        if not args.no_verify:
            try:
                me = hglib.fetch_me(jwt)
                if not email:
                    email = me.get("email") or ""
                print(f"Verified JWT for {email or name}.")
            except hglib.HoneygainAPIError as exc:
                print(f"Error: JWT verification failed: {exc}", file=sys.stderr)
                return 1
        if not email and interactive:
            email = input("Email (needed for honeygain-start): ").strip()
    else:
        if not email:
            email = input("Honeygain email: ").strip()
        if not password:
            password = getpass.getpass("Honeygain password: ")
        if not email or not password:
            print("Error: email and password are required.", file=sys.stderr)
            return 1
        try:
            jwt = hglib.login(email, password)
            print("Logged in and saved JWT.")
        except hglib.HoneygainAPIError as exc:
            print(f"Error: login failed: {exc}", file=sys.stderr)
            return 1

    if interactive and not args.device:
        entered = input(f"Device name [{device}]: ").strip()
        if entered:
            device = entered

    store["accounts"][name] = {
        "email": email,
        "jwt": jwt,
        "device": device,
    }
    if not store.get("active") or args.use:
        store["active"] = name

    hglib.save_store(store, args.store)
    status = " (now active)" if store["active"] == name else ""
    print(f"Saved account '{name}'{status} in {args.store}")
    return 0


def cmd_use(args):
    store = hglib.load_store(args.store)
    name = args.name.strip()
    if name not in store["accounts"]:
        available = ", ".join(store["accounts"].keys()) or "none"
        print(f"Error: account '{name}' not found. Available: {available}", file=sys.stderr)
        return 1
    store["active"] = name
    hglib.save_store(store, args.store)
    email = store["accounts"][name].get("email") or "(email not set)"
    print(f"Switched active account to '{name}' ({email})")
    return 0


def cmd_remove(args):
    store = hglib.load_store(args.store)
    name = args.name.strip()
    if name not in store["accounts"]:
        print(f"Error: account '{name}' not found.", file=sys.stderr)
        return 1
    del store["accounts"][name]
    if store.get("active") == name:
        remaining = list(store["accounts"].keys())
        store["active"] = remaining[0] if remaining else None
    hglib.save_store(store, args.store)
    print(f"Removed account '{name}'.")
    if store["active"]:
        print(f"Active account is now '{store['active']}'.")
    return 0


def cmd_refresh(args):
    store = hglib.load_store(args.store)
    name, acct = hglib.get_account(store, args.name)
    if not acct:
        print(f"Error: account '{name or '(none)'}' not found.", file=sys.stderr)
        return 1

    if args.token:
        jwt = args.token.strip()
        if not args.no_verify:
            try:
                me = hglib.fetch_me(jwt)
                if me.get("email") and not acct.get("email"):
                    acct["email"] = me["email"]
            except hglib.HoneygainAPIError as exc:
                print(f"Error: JWT verification failed: {exc}", file=sys.stderr)
                return 1
        acct["jwt"] = jwt
    else:
        email = args.email or acct.get("email") or ""
        password = args.password or ""
        if not email:
            if not sys.stdin.isatty():
                print("Error: email required to refresh token.", file=sys.stderr)
                return 1
            email = input("Honeygain email: ").strip()
        if not password:
            if not sys.stdin.isatty():
                print("Error: password required (or pass --token).", file=sys.stderr)
                return 1
            password = getpass.getpass(f"Password for {email}: ")
        try:
            acct["jwt"] = hglib.login(email, password)
            acct["email"] = email
        except hglib.HoneygainAPIError as exc:
            print(f"Error: login failed: {exc}", file=sys.stderr)
            return 1

    hglib.save_store(store, args.store)
    print(f"Updated JWT for account '{name}'.")
    return 0


def main():
    parser = argparse.ArgumentParser(
        description="Manage and switch between multiple Honeygain accounts."
    )
    parser.add_argument(
        "--store",
        default=hglib.ACCOUNTS_PATH,
        help=f"Path to accounts JSON file (default: {hglib.ACCOUNTS_PATH})",
    )
    sub = parser.add_subparsers(dest="command")

    p_list = sub.add_parser("list", aliases=["ls"], help="List all saved accounts")
    p_list.set_defaults(func=cmd_list)

    p_cur = sub.add_parser("current", help="Show the currently active account")
    p_cur.set_defaults(func=cmd_current)

    p_add = sub.add_parser("add", help="Add or update a Honeygain account profile")
    p_add.add_argument("name", help="Short alias (e.g. main, work, phone2)")
    p_add.add_argument("--email", help="Honeygain account email")
    p_add.add_argument("--pass", dest="password", help="Honeygain account password")
    p_add.add_argument("--token", "--jwt", dest="token", help="Existing JWT access token")
    p_add.add_argument("--device", help="Default device name for honeygain-start")
    p_add.add_argument("--use", action="store_true", help="Switch to this account after saving")
    p_add.add_argument("--no-verify", action="store_true", help="Skip online JWT verification")
    p_add.set_defaults(func=cmd_add)

    p_use = sub.add_parser("use", aliases=["switch"], help="Switch the active account")
    p_use.add_argument("name", help="Saved account alias")
    p_use.set_defaults(func=cmd_use)

    p_rm = sub.add_parser("remove", aliases=["rm"], help="Remove a saved account")
    p_rm.add_argument("name", help="Saved account alias")
    p_rm.set_defaults(func=cmd_remove)

    p_ref = sub.add_parser("refresh", help="Refresh JWT for an account")
    p_ref.add_argument("name", nargs="?", help="Account alias (default: active)")
    p_ref.add_argument("--email", help="Account email override")
    p_ref.add_argument("--pass", dest="password", help="Account password override")
    p_ref.add_argument("--token", "--jwt", dest="token", help="New JWT access token")
    p_ref.add_argument("--no-verify", action="store_true", help="Skip online JWT verification")
    p_ref.set_defaults(func=cmd_refresh)

    args = parser.parse_args()
    if not args.command:
        return cmd_list(args)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
