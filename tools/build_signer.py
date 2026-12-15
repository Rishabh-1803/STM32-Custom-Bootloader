"""Build an isolated signed-only loader against an independently pinned public key."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile

from build_firmware import build
from verify_recovery import PUBLIC_HEADER, load_key


def fingerprint(key):
    return hashlib.sha256(key).hexdigest()


def generate_header(directory, key, expected):
    if len(key) != 32 or fingerprint(key) != expected:
        raise ValueError("Expected a raw 32-byte signer matching the independent SHA-256")
    if key == load_key(PUBLIC_HEADER).public_bytes_raw():
        raise ValueError("Development key forbidden")
    values = ", ".join(map(str, key))
    with (directory / "bench_public_key.h").open("x", encoding="ascii") as out:
        out.write("static const uint8_t bench_public_key[32] = {" + values + "};\n")


def check_anchor(binary, key):
    if key not in binary or load_key(PUBLIC_HEADER).public_bytes_raw() in binary:
        raise ValueError("Unexpected loader public key material")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("signer", type=Path)
    cli.add_argument("fingerprint", help="Lowercase SHA-256 from an independent trusted record")
    cli.add_argument("output", type=Path, help="New directory for the loader and build record")
    cli.add_argument("--toolchain-bin", type=Path)
    args = cli.parse_args()
    prefix = "arm-none-eabi-"
    if args.toolchain_bin:
        prefix = str(args.toolchain_bin.resolve() / prefix)
    try:
        key = args.signer.read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            generate_header(work, key, args.fingerprint)
            report = build("Bootloader", work, prefix, anchor_dir=work)
            binary = (work / "Bootloader.bin").read_bytes()
            check_anchor(binary, key)
            report.update(signer_sha256=fingerprint(key), profile="signed-only")
            args.output.mkdir(exist_ok=False)
            with (args.output / "signer.json").open("x", encoding="ascii") as f:
                print(json.dumps(report, indent=2), file=f)
            with (args.output / "Bootloader.bin").open("xb") as f:
                f.write(binary)
        print("Loader SHA-256", report["sha256"])
    except (OSError, ValueError) as exc:
        cli.exit(1, f"Stopped: {exc}\n")


if __name__ == "__main__":
    main()
