"""Compile the production boot path with a host HAL and ephemeral trust anchor."""
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from build_signer import check_anchor, fingerprint, generate_header
from verify_recovery import PUBLIC_HEADER, load_key
from sign_image import TARGET, package
from test_verify_recovery import record


class BootTests(unittest.TestCase):
    def test_restart_after_each_flash_operation(self):
        self.exercise([])

    def test_protected_floor_model(self):
        self.exercise(["-DF411_VERSION_FLOOR"])

    def test_build_anchor_checks(self):
        signer = Ed25519PrivateKey.generate().public_key().public_bytes_raw()
        bench = load_key(PUBLIC_HEADER).public_bytes_raw()
        with tempfile.TemporaryDirectory() as folder:
            for bad, expected in [(signer, fingerprint(bench)), (bench, fingerprint(bench)),
                                  (signer[:-1], fingerprint(signer[:-1]))]:
                with self.assertRaises(ValueError):
                    generate_header(Path(folder), bad, expected)
        for binary in (bench, signer + bench, b""):
            with self.assertRaises(ValueError):
                check_anchor(binary, signer)

    def exercise(self, flags):
        tools = Path(__file__).resolve().parent
        core = tools.parent / "Bootloader/Core"
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            key = Ed25519PrivateKey.generate()
            retired = Ed25519PrivateKey.generate()
            public = key.public_key().public_bytes_raw()
            generate_header(root, public, fingerprint(public))
            (root / "main.h").write_text("/* HAL supplied by host_boot.c */\n")
            # Odd length exercises padding of the final flash word.
            vectors = struct.pack("<II", 0x20020000, TARGET + 9)
            records = root / "records.bin"
            records.write_bytes(b"".join(
                record(package(vectors + payload, version, signer))
                for version, payload, signer in [(1, b"old!!", key), (2, b"new!!", key),
                                                  (3, b"stale", retired)]))
            exe = root / "boot.exe"
            sources = ["version_floor.c", "signed_image.c", "monocypher.c", "monocypher-ed25519.c"]
            subprocess.run([
                "gcc", *flags, "-std=c11", "-O2", "-Wno-int-to-pointer-cast",
                "-I", root, "-I", core / "Inc", "-I", core / "Src",
                tools / "host_boot.c", *(core / "Src" / src for src in sources),
                "-o", exe], check=True, timeout=90)
            check_anchor(exe.read_bytes(), public)
            subprocess.run([exe, records], check=True, timeout=30)
