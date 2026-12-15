"""Offline audit of a promoted Blackpill and optional post-rejection readback."""
import argparse
import hashlib
from pathlib import Path
import struct
import zlib

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from verify_recovery import PUBLIC_HEADER, load_key, verify_package


def sha(data):
    return hashlib.sha256(data).hexdigest()


def audit(flash, loader, expected_loader, package, key, *, sector3=None):
    if len(flash) != 512 * 1024:
        raise ValueError("Expected the entire 512 KiB main flash")
    if not 8 <= len(loader) <= 65536 or sha(loader) != expected_loader:
        raise ValueError("Loader length or fingerprint mismatch")
    end = 65536
    if sector3 is not None:
        end = 49152
        if len(loader) > end or sha(flash[end:65536]) != sector3:
            raise ValueError("Unexpected archived sector 3")
    if key.public_bytes_raw() not in loader or flash[:end] != loader.ljust(end, b"\xff"):
        raise ValueError("Loader region or public key mismatch")
    version, payload = verify_package(package, key)
    record = struct.pack("<4sIII", b"STG1", len(package), zlib.crc32(package), 0xffffffff) + package
    for name, offset, expected in (
        ("active", 0x10000, payload), ("backup", 0x40000, record),
        ("candidate", 0x60000, record),
        ("flags", 0x65000, struct.pack("<II", 0x54524931, 0x4F4B4131)),
    ):
        if flash[offset:offset+len(expected)] != expected:
            raise ValueError(f"Unexpected {name} bytes")
    return version


def compare(before, after):
    if before.samefile(after):
        raise ValueError("Use two separate captures")
    data = before.read_bytes()
    other = after.read_bytes()
    if len(data) != 524288 or len(other) != len(data):
        raise ValueError("Expected two complete main flash captures")
    if data != other:
        index = next(i for i, (a, b) in enumerate(zip(data, other)) if a != b)
        raise ValueError(f"First change at 0x{0x08000000 + index:08X}")
    return sha(data)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="mode", required=True)
    check = commands.add_parser("promotion")
    for name in ("capture", "loader", "package"):
        check.add_argument(name, type=Path)
    check.add_argument("loader_sha256")
    keys = check.add_mutually_exclusive_group(required=True)
    keys.add_argument("--bench", action="store_true")
    keys.add_argument("--signer", type=Path)
    check.add_argument("--fingerprint")
    check.add_argument("--bench-sector3-sha256", help="Historical bench captures only")
    diff = commands.add_parser("unchanged")
    diff.add_argument("before", type=Path)
    diff.add_argument("after", type=Path)
    args = cli.parse_args()
    try:
        if args.mode == "unchanged":
            print("PASS identical main flash SHA-256", compare(args.before, args.after))
            return
        loader = args.loader.read_bytes()
        key = load_key(PUBLIC_HEADER)
        if args.signer and args.bench_sector3_sha256 is not None:
            cli.error("Archived sector 3 is only allowed with --bench")
        if args.signer:
            raw = args.signer.read_bytes()
            if sha(raw) != args.fingerprint or key.public_bytes_raw() in loader:
                raise ValueError("Check signer fingerprint and exclude development key")
            key = Ed25519PublicKey.from_public_bytes(raw)
        elif args.fingerprint:
            cli.error("--fingerprint requires --signer")
        version = audit(args.capture.read_bytes(), loader, args.loader_sha256,
                        args.package.read_bytes(), key, sector3=args.bench_sector3_sha256)
        if args.bench_sector3_sha256:
            print("Historical sector 3 matched the supplied digest")
        print(f"PASS loader and promoted v{version} records")
    except (ValueError, OSError) as exc:
        cli.exit(1, f"Stopped: {exc}\n")


if __name__ == "__main__":
    main()
