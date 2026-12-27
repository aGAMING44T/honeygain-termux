#!/usr/bin/env python3
"""Download, SHA-256 verify, and extract a Docker Hub OCI image into a rootfs.

Designed for unprivileged Termux/Android environments:
- Skips device nodes and FIFOs (no mknod required)
- Converts hard links into file copies (Android blocks link())
- Applies OCI whiteout files (.wh.* and .wh..wh..opq)
- Keeps executable bits and ensures owner rwx on dirs so files remain removable
"""

import argparse
import hashlib
import json
import os
import shutil
import sys
import tarfile
import urllib.request

INDEX_ACCEPT = (
    "application/vnd.oci.image.index.v1+json, "
    "application/vnd.docker.distribution.manifest.list.v2+json, "
    "application/vnd.oci.image.manifest.v1+json, "
    "application/vnd.docker.distribution.manifest.v2+json"
)
MANIFEST_ACCEPT = (
    "application/vnd.oci.image.manifest.v1+json, "
    "application/vnd.docker.distribution.manifest.v2+json"
)


def fetch_json(url, headers=None):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_token(repo):
    url = f"https://auth.docker.io/token?service=registry.docker.io&scope=repository:{repo}:pull"
    return fetch_json(url)["token"]


def norm_rel(name):
    name = name.lstrip("/")
    while name.startswith("./"):
        name = name[2:]
    return os.path.normpath(name) if name else "."


def safe_join(rootfs, rel):
    """Join rel to rootfs, resolving parent symlinks as if rootfs were "/"."""
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if ".." in parts:
        raise RuntimeError(f"Unsafe path in layer archive: {rel}")
    if not parts:
        return rootfs
    cur, todo, hops = rootfs, parts[:-1], 0
    while todo:
        part = todo.pop(0)
        if part in ("", "."):
            continue
        if part == "..":
            if cur != rootfs:
                cur = os.path.dirname(cur)
            continue
        nxt = os.path.join(cur, part)
        if os.path.islink(nxt):
            hops += 1
            if hops > 40:
                raise RuntimeError(f"Symlink loop in layer archive: {rel}")
            target = os.readlink(nxt)
            if target.startswith("/"):
                cur = rootfs
            todo = target.split("/") + todo
        else:
            cur = nxt
    return os.path.join(cur, parts[-1])


def remove_any(path):
    if os.path.islink(path) or os.path.isfile(path):
        os.unlink(path)
    elif os.path.isdir(path):
        shutil.rmtree(path)


def download_blob(repo, digest, token, dest):
    algo, expected = digest.split(":", 1)
    if algo != "sha256":
        raise RuntimeError(f"Unsupported digest algorithm: {algo}")

    if os.path.exists(dest):
        h = hashlib.sha256()
        with open(dest, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        if h.hexdigest() == expected:
            print(f"  reusing verified {os.path.basename(dest)}")
            return

    url = f"https://registry-1.docker.io/v2/{repo}/blobs/{digest}"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    h = hashlib.sha256()
    with urllib.request.urlopen(req, timeout=60) as resp, open(dest, "wb") as out:
        while True:
            chunk = resp.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
            out.write(chunk)

    actual = h.hexdigest()
    if actual != expected:
        os.unlink(dest)
        raise RuntimeError(f"SHA-256 mismatch for {digest}: expected {expected}, got {actual}")
    print(f"  verified sha256:{actual[:12]}...")


def extract_layer(tar_path, rootfs):
    dir_modes = []
    hardlinks = []

    with tarfile.open(tar_path, "r:*") as tf:
        members = tf.getmembers()

        # Process OCI whiteouts before extracting entries from this layer.
        for m in members:
            rel = norm_rel(m.name)
            base = os.path.basename(rel)
            parent = os.path.dirname(rel)
            if base == ".wh..wh..opq":
                pdir = safe_join(rootfs, parent)
                if os.path.isdir(pdir):
                    for entry in os.listdir(pdir):
                        remove_any(os.path.join(pdir, entry))
            elif base.startswith(".wh."):
                target = safe_join(rootfs, os.path.join(parent, base[4:]))
                if os.path.lexists(target):
                    remove_any(target)

        # Extract directories, symlinks, and regular files.
        for m in members:
            rel = norm_rel(m.name)
            if rel == "." or rel == "dev" or rel.startswith("dev/"):
                continue
            if os.path.basename(rel).startswith(".wh."):
                continue
            if m.isdev() or m.isfifo():
                continue

            dest = safe_join(rootfs, rel)
            os.makedirs(os.path.dirname(dest), exist_ok=True)

            if m.isdir():
                if os.path.islink(dest) or os.path.isfile(dest):
                    os.unlink(dest)
                os.makedirs(dest, exist_ok=True)
                dir_modes.append((dest, (m.mode & 0o777) | 0o700))
            elif m.issym():
                if os.path.lexists(dest):
                    remove_any(dest)
                os.symlink(m.linkname, dest)
            elif m.islnk():
                hardlinks.append((dest, safe_join(rootfs, norm_rel(m.linkname)), m.mode))
            elif m.isreg():
                if os.path.lexists(dest):
                    remove_any(dest)
                src = tf.extractfile(m)
                if src is None:
                    continue
                with open(dest, "wb") as out:
                    shutil.copyfileobj(src, out)
                os.chmod(dest, (m.mode & 0o777) | 0o600)

        # Convert hard links to copies (Android SELinux forbids link()).
        for dest, src_path, raw_mode in hardlinks:
            if os.path.lexists(dest):
                remove_any(dest)
            if os.path.exists(src_path) and os.path.isfile(src_path):
                shutil.copy2(src_path, dest)
                os.chmod(dest, (raw_mode & 0o777) | 0o600)
            else:
                print(f"  warning: hardlink target missing: {src_path} -> {dest}", file=sys.stderr)

        # Restore directory permissions deepest-first.
        for d, mode in sorted(dir_modes, key=lambda x: len(x[0]), reverse=True):
            try:
                os.chmod(d, mode)
            except OSError:
                pass


def main():
    parser = argparse.ArgumentParser(description="Extract a Docker Hub OCI image for proot.")
    parser.add_argument("--repo", required=True, help="Docker Hub repo (e.g. honeygain/honeygain)")
    parser.add_argument("--tag", default="latest", help="Image tag (default: latest)")
    parser.add_argument("--arch", default="arm64", help="Target linux architecture (default: arm64)")
    parser.add_argument("--rootfs", required=True, help="Destination rootfs directory")
    parser.add_argument("--cache-dir", required=True, help="Temporary download directory")
    args = parser.parse_args()

    rootfs = os.path.abspath(args.rootfs)
    os.makedirs(args.cache_dir, exist_ok=True)

    print(f"Authenticating with Docker Hub for {args.repo}:{args.tag}...")
    token = get_token(args.repo)
    index_url = f"https://registry-1.docker.io/v2/{args.repo}/manifests/{args.tag}"
    index = fetch_json(
        index_url,
        {"Authorization": f"Bearer {token}", "Accept": INDEX_ACCEPT},
    )

    if "manifests" in index:
        matches = [
            m
            for m in index["manifests"]
            if m.get("platform", {}).get("os") == "linux"
            and m.get("platform", {}).get("architecture") == args.arch
        ]
        if not matches:
            available = [
                f"{m.get('platform', {}).get('os')}/{m.get('platform', {}).get('architecture')}"
                for m in index["manifests"]
            ]
            raise RuntimeError(
                f"No linux/{args.arch} manifest found for {args.repo}:{args.tag}. "
                f"Available: {', '.join(available)}"
            )
        # 32-bit ARM images can list several variants; prefer v7.
        matches.sort(key=lambda m: m["platform"].get("variant") != "v7")
        digest = matches[0]["digest"]
        print(f"Selected linux/{args.arch} manifest: {digest}")
        manifest = fetch_json(
            f"https://registry-1.docker.io/v2/{args.repo}/manifests/{digest}",
            {"Authorization": f"Bearer {token}", "Accept": MANIFEST_ACCEPT},
        )
    else:
        manifest = index

    layers = manifest.get("layers", [])
    if not layers:
        raise RuntimeError("No layers found in image manifest.")

    if os.path.exists(rootfs):
        shutil.rmtree(rootfs)
    os.makedirs(rootfs, exist_ok=True)

    print(f"Downloading and extracting {len(layers)} layers...")
    for idx, layer in enumerate(layers, 1):
        digest = layer["digest"]
        size_mb = layer.get("size", 0) / 1e6
        print(f"[{idx}/{len(layers)}] {digest[:19]}... ({size_mb:.2f} MB)")
        tar_path = os.path.join(args.cache_dir, f"layer-{idx}.tar.gz")
        download_blob(args.repo, digest, token, tar_path)
        extract_layer(tar_path, rootfs)
        os.remove(tar_path)

    print("All layers extracted successfully.")


if __name__ == "__main__":
    main()
