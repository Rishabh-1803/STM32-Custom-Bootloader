"""Authenticate a signed Blackpill update offline before opening a serial port."""
import argparse
import hashlib
from pathlib import Path

from envelope import MAGIC, authenticate
from verify_recovery import PUBLIC_HEADER, load_key, verify_package


def inspect_update(data, key, current_version=None, reference=None):
    encrypted = data.startswith(MAGIC)
    if encrypted:
        version = authenticate(data, key)
    else:
        version, payload = verify_package(data, key)
    if current_version is not None:
        if not 1 <= current_version <= 0xffffffff:
            raise ValueError("Expected a positive 32-bit confirmed version")
        if version <= current_version:
            raise ValueError(f"v{version} is not newer than confirmed v{current_version}")
    if encrypted:
        if reference is not None:
            raise ValueError("Compare the reference with the inner signed package, not ciphertext")
        return (f"PASS v{version}, encrypted envelope signature verified, {len(data)} bytes\n"
                f"Device decryption pending. Package SHA-256 {hashlib.sha256(data).hexdigest()}")
    if reference is not None and payload != reference:
        raise ValueError("Payload differs from the expected application binary")
    return (f"PASS v{version}, {len(payload)} payload bytes, {len(data)} package bytes\n"
            f"Package SHA-256 {hashlib.sha256(data).hexdigest()}\n"
            f"Payload SHA-256 {hashlib.sha256(payload).hexdigest()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("--key-header", type=Path, default=PUBLIC_HEADER)
    parser.add_argument("--current-version", type=int, help="confirmed version from board readback")
    parser.add_argument("--reference", type=Path, help="expected unsigned application binary")
    args = parser.parse_args()
    try:
        reference = args.reference.read_bytes() if args.reference else None
        print(inspect_update(args.package.read_bytes(), load_key(args.key_header),
                             args.current_version, reference))
    except (ValueError, OSError) as error:
        parser.exit(1, f"FAIL {error}\n")
