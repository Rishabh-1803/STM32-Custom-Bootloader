"""Sign a bounded Blackpill staging package using an externally supplied Ed25519 PEM."""
import argparse
import struct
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
    args = parser.parse_args()
    key = serialization.load_pem_private_key(args.key.read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        parser.error("Expected an Ed25519 signing key")
    signed = package(args.image.read_bytes(), args.version, key)
    with args.output.open("xb") as output:
        output.write(signed)
