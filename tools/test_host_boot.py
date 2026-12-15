"""Compile the production boot path with a host HAL and ephemeral trust anchor."""
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from sign_image import TARGET, package
from test_verify_recovery import record


class BootTests(unittest.TestCase):
    def test_restart_after_each_flash_operation(self):
        self.exercise([])

    def test_protected_floor_model(self):
        self.exercise(["-DF411_VERSION_FLOOR"])

    def exercise(self, flags):
        tools = Path(__file__).resolve().parent
        core = tools.parent / "Bootloader/Core"
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            key = Ed25519PrivateKey.generate()
            public = ", ".join(map(str, key.public_key().public_bytes_raw()))
            (root / "bench_public_key.h").write_text(
                "static const uint8_t bench_public_key[32] = {" + public + "};\n")
            (root / "main.h").write_text("/* HAL supplied by host_boot.c */\n")
            # Odd length exercises padding of the final flash word.
            vectors = struct.pack("<II", 0x20020000, TARGET + 9)
            records = root / "records.bin"
            records.write_bytes(b"".join(
                record(package(vectors + payload, version, key))
                for version, payload in [(1, b"old!!"), (2, b"new!!")]))
            exe = root / "boot.exe"
            sources = ["version_floor.c", "signed_image.c", "monocypher.c", "monocypher-ed25519.c"]
            subprocess.run([
                "gcc", *flags, "-std=c11", "-O2", "-Wno-int-to-pointer-cast",
                "-I", root, "-I", core / "Inc", "-I", core / "Src",
                tools / "host_boot.c", *(core / "Src" / src for src in sources),
                "-o", exe], check=True, timeout=90)
            subprocess.run([exe, records], check=True, timeout=30)
