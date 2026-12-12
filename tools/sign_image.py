"""Sign a bounded Blackpill staging package using an externally supplied Ed25519 PEM."""
import argparse
import struct
from getpass import getpass
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

HEADER = struct.Struct("<4sIII")
TARGET = 0x08010000
MAGIC = b"F411"


def package(image, version, key):
    if not 8 <= len(image) <= 16384 - HEADER.size - 64:
        raise ValueError("Image exceeds staging bounds or lacks application vectors")
    if not 1 <= version <= 0xffffffff:
        raise ValueError("Expected a positive 32-bit version")
    message = HEADER.pack(MAGIC, TARGET, version, len(image)) + image
    return message + key.sign(message)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--key", required=True, type=Path)
    parser.add_argument("--version", required=True, type=int)
    parser.add_argument("--encrypted", action="store_true", help="prompt for the private PEM passphrase")
    parser.add_argument("--key-header", type=Path, help="require the matching compiled public key")
    parser.add_argument("--transport-key", type=Path, help="wrap for an encrypted-only loader using a separate raw 32-byte key")
    args = parser.parse_args()
    password = getpass("Private key passphrase: ").encode() if args.encrypted else None
    try:
        key = serialization.load_pem_private_key(args.key.read_bytes(), password=password)
    except (ValueError, TypeError, OSError):
        parser.error("Cannot open PEM. Check key type, --encrypted and passphrase.")
    if not isinstance(key, Ed25519PrivateKey):
        parser.error("Expected an Ed25519 signing key")
    if args.key_header:
        from verify_recovery import load_key
        if load_key(args.key_header).public_bytes_raw() != key.public_key().public_bytes_raw():
            parser.error("Signing key does not match the selected public header")
    signed = package(args.image.read_bytes(), args.version, key)
    if args.transport_key:
        from envelope import wrap
        signed = wrap(signed, key, args.transport_key.read_bytes())
    with args.output.open("xb") as output:
        output.write(signed)
