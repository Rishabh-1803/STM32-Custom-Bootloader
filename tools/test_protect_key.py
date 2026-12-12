"""Use disposable keys. Never load the developer's private key in tests."""
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization as pem
from protect_key import protect, load_key
from verify_recovery import verify_package


class KeyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.pw = "test fixture only"
        self.folder = self.root / "new"
        self.fp = protect(self.folder, self.pw)
        self.header = self.folder / "bench_public_key.h"
        self.secret = self.folder / "signing.pem"

    def test_encrypted_signer(self):
        image = self.root / "app.bin"
        image.write_bytes(bytes.fromhex("000002200900010800bf"))
        dest = self.root / "app.signed"
        args = ["sign_image", str(image), str(dest), "--version", "8", "--encrypted",
                "--key", str(self.secret), "--key-header", str(self.header)]
        with patch.object(sys, "argv", args), patch("getpass.getpass", return_value=self.pw):
            runpy.run_module("sign_image", run_name="__main__")
        self.assertEqual(verify_package(dest.read_bytes(), load_key(self.header)), (8, image.read_bytes()))

    def test_no_overwrite_and_wrong_password(self):
        original = self.secret.read_bytes()
        with self.assertRaises(FileExistsError):
            protect(self.folder, self.pw)
        with self.assertRaises(ValueError):
            pem.load_pem_private_key(original, b"incorrect")
        self.assertEqual(self.secret.read_bytes(), original)

    def test_wrap_keeps_identity_and_rejects_mismatch(self):
        key = pem.load_pem_private_key(self.secret.read_bytes(), self.pw.encode())
        source = self.root / "source.pem"
        data = key.private_bytes(pem.Encoding.PEM, pem.PrivateFormat.PKCS8, pem.NoEncryption())
        source.write_bytes(data)
        self.assertEqual(protect(self.root / "copy", self.pw, source, self.header), self.fp)
        self.assertEqual(source.read_bytes(), data)
        other = self.root / "other"
        protect(other, self.pw)
        with self.assertRaisesRegex(ValueError, "does not match"):
            protect(self.root / "wrong", self.pw, source, other / "bench_public_key.h")
