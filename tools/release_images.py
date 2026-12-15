"""Assemble sparse development provisioning images using public signed bench fixtures."""
import argparse
import base64
import hashlib
from pathlib import Path
import struct
import zlib

from verify_recovery import load_key, verify_package

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = {
    "v0.2.0": (2, "b7cc8922383eaf7bd1b32d4a14b5cdd90ad92fcefb96f8715eae7efde071d4f7"),
    "v0.3.0-rc.1": (7, "52993f321aa4888a7776afd7c2d135bc2094326ab2f0c37fd15edcf83c3893c0"),
    "v0.3.0": (7, "52993f321aa4888a7776afd7c2d135bc2094326ab2f0c37fd15edcf83c3893c0"),
}


def assemble(tag, source, loader, out):
    from intelhex import IntelHex
    version, digest = FIXTURES[tag]
    encoded = (ROOT / f"fixtures/blink-v{version}.signed.b64").read_bytes()
    package = base64.b64decode(b"".join(encoded.split()), validate=True)
    key = load_key(source / "Bootloader/Core/Inc/bench_public_key.h")
    number, app = verify_package(package, key)
    if number != version or hashlib.sha256(app).hexdigest() != digest:
        raise ValueError("Unexpected signed bench fixture")
    sp, pc = struct.unpack_from("<II", loader)
    if not 8 <= len(loader) <= 65536 or sp != 0x20020000 or not pc & 1 or not 0x08000008 <= pc - 1 < 0x08000000 + len(loader):
        raise ValueError("Invalid loader vectors or size")
    if key.public_bytes_raw() not in loader:
        raise ValueError("Missing trust anchor in loader")
    record = struct.pack("<4sIII", b"STG1", len(package), zlib.crc32(package), 0xffffffff) + package
    out.mkdir(parents=True, exist_ok=False)
    segments = [(0x08000000, "Bootloader.bin", loader),
                (0x08010000, "App_Blink.bin", app),
                (0x08040000, "BackupRecord.bin", record)]
    ihex = IntelHex()
    for address, name, data in segments:
        (out / name).write_bytes(data)
        ihex.puts(address, data)
    path = out / "Blackpill-blank-board.hex"
    ihex.write_hex_file(str(path))
    copy = IntelHex(str(path))
    if copy.segments() != [(a, a + len(data)) for a, _, data in segments]:
        raise ValueError("Unexpected occupied ranges")
    for address, _, data in segments:
        if copy.gets(address, len(data)) != data:
            raise ValueError("HEX verification failed")
    (out / "App_Blink.signed").write_bytes(package)
    (out / "FLASHING.txt").write_text(f"""STM32F411CEU6 Blackpill, 512 KiB, development only. Release {tag}.
The loader was rebuilt from this tag. App_Blink is the archived signed bench
payload v{version}. Its build may differ from a fresh compilation of the source.
This combined image was checked offline. A new hardware run is pending.

For an otherwise blank board with erased sectors 4 through 7, use ST-Link
and STM32CubeProgrammer to program Blackpill-blank-board.hex with verification.
The HEX file contains all three required regions. Release KEY and reset.
The blink demo should run. Hold KEY during reset to request update mode.
Do not use this provisioning image on a board with data or installed firmware.
It replaces the loader, application and confirmed backup. It omits sector 7.
An old candidate left there may influence boot. Do not mix releases.

Alternative raw BIN addresses for the same blank target:
Bootloader.bin     0x08000000
App_Blink.bin      0x08010000
BackupRecord.bin   0x08040000  (signed baseline required for boot)
App_Blink.signed is a transport package. Never program it as a raw BIN.
This demo trusts a development public key. No private key is included.
""", encoding="ascii")
    sums = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n"
                   for p in sorted(out.iterdir()))
    (out / "SHA256SUMS.txt").write_text(sums, encoding="ascii")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag", choices=FIXTURES)
    parser.add_argument("source", type=Path)
    parser.add_argument("loader", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    assemble(args.tag, args.source, args.loader.read_bytes(), args.output)
