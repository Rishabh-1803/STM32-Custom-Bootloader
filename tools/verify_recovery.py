"""Verify one saved STM32F411 rollback or promotion capture offline."""
import argparse
import re
import struct
import zlib
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from sign_image import HEADER, MAGIC, TARGET

PUBLIC_HEADER = Path(__file__).resolve().parents[1] / "Bootloader/Core/Inc/bench_public_key.h"


def load_key(path):
    source = path.read_text(encoding="utf-8")
    match = re.search(r"bench_public_key\s*\[32\]\s*=\s*\{([^}]*)\}", source)
    if not match:
        raise ValueError("Expected a 32-byte bench_public_key initializer")
    values = [int(item.strip(), 0) for item in match[1].split(",") if item.strip()]
    return Ed25519PublicKey.from_public_bytes(bytes(values))


def signed_record(path, key):
    data = path.read_bytes()
    if len(data) < 16:
        raise ValueError(f"{path.name}: truncated record")
    marker, length, crc = struct.unpack_from("<4sII", data)
    package = data[16:]
    if marker != b"STG1" or length != len(package) or not 88 <= length <= 16384:
        raise ValueError(f"{path.name}: invalid record header or size")
    if zlib.crc32(package) != crc:
        raise ValueError(f"{path.name}: CRC mismatch")
    return verify_package(package, key, path.name)


def verify_package(package, key, name="package"):
    if not 88 <= len(package) <= 16384:
        raise ValueError(f"{name}: invalid package size")
    try:
        key.verify(package[-64:], package[:-64])
    except InvalidSignature as error:
        raise ValueError(f"{name}: invalid signature") from error
    magic, address, version, size = HEADER.unpack_from(package)
    payload = package[HEADER.size:-64]
    if magic != MAGIC or address != TARGET or not version or size != len(payload):
        raise ValueError(f"{name}: invalid signed header")
    stack, entry = struct.unpack_from("<II", payload)
    if not 0x20000000 < stack <= 0x20020000 or stack & 7:
        raise ValueError(f"{name}: invalid stack pointer")
    if not entry & 1 or not TARGET <= (entry & ~1) < TARGET + size:
        raise ValueError(f"{name}: invalid reset vector")
    return version, payload


def verify(directory, outcome, key):
    backup = signed_record(directory / "backup.bin", key)
    candidate = signed_record(directory / "candidate.bin", key)
    if (directory / "active.bin").read_bytes() != backup[1]:
        raise ValueError("Active application differs from the signed backup")
    promoted = outcome == "promotion"
    health = 0x4F4B4131 if promoted else 0xFFFFFFFF
    if (directory / "flags.bin").read_bytes() != struct.pack("<II", 0x54524931, health):
        raise ValueError("Unexpected trial or health marker")
    if promoted and candidate != backup:
        raise ValueError("Promoted version or payload differs from the candidate")
    if not promoted and candidate[0] <= backup[0]:
        raise ValueError("Expected a newer unconfirmed candidate")
    return f"PASS {outcome} - active and backup v{backup[0]}, candidate v{candidate[0]}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("outcome", choices=("rollback", "promotion"))
    parser.add_argument("--key-header", type=Path, default=PUBLIC_HEADER)
    args = parser.parse_args()
    try:
        print(verify(args.directory, args.outcome, load_key(args.key_header)))
    except (OSError, ValueError) as error:
        parser.exit(1, f"FAIL {error}\n")
