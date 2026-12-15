"""Run the detached signing CLI with independent, disposable OpenSSL signers."""
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import release_registry as reg
import release_station as station


@unittest.skipUnless(shutil.which("openssl"), "Requires OpenSSL 3 pkeyutl")
class ExternalSignerTest(unittest.TestCase):
    def test_external_handoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def run(module, *args):
                return subprocess.run([sys.executable, "-B", module.__file__, *args],
                                      cwd=root, check=True, capture_output=True,
                                      text=True, timeout=15).stdout

            def sign(key, src, dest):
                # Ephemeral test key inside the private temporary test directory.
                pem = key.private_bytes(serialization.Encoding.PEM,
                                        serialization.PrivateFormat.PKCS8,
                                        serialization.NoEncryption())
                path = root/(dest+".test-key")
                path.write_bytes(pem)
                subprocess.run(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", path.name,
                                "-in", src, "-out", dest], cwd=root,
                               check=True, timeout=10)

            admin, signer, reviewer = [Ed25519PrivateKey.generate() for _ in range(3)]
            (root/"admin.pub").write_bytes(admin.public_key().public_bytes_raw())
            policy = dict(signer=signer.public_key().public_bytes_raw().hex(),
                          approver=reviewer.public_key().public_bytes_raw().hex(),
                          last_approved=10, retired=[])
            (root/"policy.json").write_text(json.dumps(policy))
            (root/"blink.bin").write_bytes(struct.pack("<II", 0x20020000, 0x08010009)+b"demo")
            args = (reg, "registry.db", "admin.pub")
            run(*args, "genesis", "statement", "policy.json", "init")
            sign(admin, "init", "init.sig")
            head = run(*args, "genesis", "policy", "policy.json", "init.sig").split()[1]
            run(*args, head, "audit", "--export", "active.json", "--export-signer", "signer.pub")
            self.assertEqual((root/"signer.pub").read_bytes(), signer.public_key().public_bytes_raw())
            run(station, "prepare", "11", "blink.bin", "request")
            run(station, "statement", "request", "active.json", "review")
            sign(reviewer, "review", "review.sig")
            previous = head
            head = run(*args, previous, "reserve", "request", "review.sig").split()[1]
            with self.assertRaises(subprocess.CalledProcessError):
                run(*args, previous, "export-request", "approved")
            self.assertFalse((root/"approved").exists())
            (root/"request").write_bytes(b"replaced on build host")
            run(*args, head, "export-request", "approved")
            with self.assertRaises(subprocess.CalledProcessError):
                run(*args, head, "export-request", "approved")
            sign(signer, "approved", "firmware.sig")
            run(station, "assemble", "approved", "active.json", "review.sig",
                "firmware.sig", "release")
            new = run(*args, head, "accept", "release").split()[1]
            self.assertNotEqual(head, new)
            with self.assertRaises(subprocess.CalledProcessError):
                run(*args, new, "export-request", "already-signed")
            self.assertIn("Last approved version 11", run(*args, new, "audit"))
            with self.assertRaises(subprocess.CalledProcessError):
                run(*args, head, "accept", "release")
