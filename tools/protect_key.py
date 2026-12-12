"""Create a passphrase-protected development key or wrap a matching existing key."""
import argparse
from getpass import getpass
import hashlib
import os
from pathlib import Path

from cryptography.hazmat.primitives import serialization as pem
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from verify_recovery import load_key, PUBLIC_HEADER


def protect(folder, password, source=None, header=PUBLIC_HEADER):
    if len(password) < 12:
        raise ValueError("Use at least 12 characters for the new passphrase")
    if source is None:
        key = Ed25519PrivateKey.generate()
    else:
        key = pem.load_pem_private_key(source.read_bytes(), password=None)
        if not isinstance(key, Ed25519PrivateKey):
            raise ValueError("Expected Ed25519")
        if key.public_key().public_bytes_raw() != load_key(header).public_bytes_raw():
            raise ValueError("Existing private key does not match the public header")
    raw = key.public_key().public_bytes_raw()
    encoded = key.private_bytes(pem.Encoding.PEM, pem.PrivateFormat.PKCS8,
                                pem.BestAvailableEncryption(password.encode()))
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    dest = folder / "signing.pem"
    with open(dest, "xb", opener=lambda p, flags: os.open(p, flags, 0o600)) as f:
        f.write(encoded)
    restored = pem.load_pem_private_key(dest.read_bytes(), password=password.encode())
    if restored.public_key().public_bytes_raw() != raw:
        raise ValueError("Encrypted key readback failed")
    values = ", ".join(f"0x{x:02x}" for x in raw)
    (folder / "bench_public_key.h").write_text(
        "#pragma once\n#include <stdint.h>\nstatic const uint8_t bench_public_key[32] = {" +
        values + "};\n", encoding="ascii")
    return hashlib.sha256(raw).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="new directory outside the repository")
    parser.add_argument("--source", type=Path, help="unencrypted PEM matching the board")
    parser.add_argument("--key-header", type=Path, default=PUBLIC_HEADER)
    args = parser.parse_args()
    if args.folder.resolve().is_relative_to(Path(__file__).resolve().parents[1]):
        parser.error("Choose an output directory outside this checkout")
    password = getpass("New passphrase: ")
    if password != getpass("Repeat passphrase: "):
        parser.error("Passphrases differ")
    try:
        print("Public key SHA-256", protect(args.folder, password, args.source, args.key_header))
    except (ValueError, TypeError, OSError) as exc:
        parser.exit(1, f"FAIL {exc}\n")
