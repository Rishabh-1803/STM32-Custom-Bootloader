"""Offline station checks. Temporary directories and disposable keys only."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
import io
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import offline_station as s


class StationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.db = self.folder/"station.db"
        self.admin, self.signer, self.approver = [Ed25519PrivateKey.generate() for _ in range(3)]
        self.root = s.public(self.admin)
        self.head, _ = s.change_policy(self.db, self.root, s.GENESIS, self.admin,
                                       s.public(self.signer), s.public(self.approver), 10)
        self.image = s.struct.pack("<II", 0x20020000, s.TARGET+9) + b"demo"
        self.message = s.station.request(self.image, 11)
        self.digest = s.station.digest(self.image)

    def reserve(self):
        self.head, _ = s.reserve(self.db, self.root, self.head, self.approver,
                                  self.message, 11, self.digest)

    def test_refuse_connected_station_before_unlock(self):
        with patch.object(sys, "platform", "linux"), \
                patch.object(s.socket, "if_nameindex", return_value=[(1, "lo"), (2, "eth0")], create=True):
            with self.assertRaisesRegex(ValueError, "loopback"):
                s.require_offline()
        with patch.object(sys, "platform", "win32"):
            with self.assertRaises(ValueError):
                s.require_offline()
        with self.assertRaises(ValueError):
            s.outside(s.CHECKOUT/"secrets")

    def test_encrypted_files_and_wrong_password(self):
        folder = self.folder/"new"
        password = b"temporary test passphrase"
        raw = s.generate(folder, password)
        with self.assertRaises(FileExistsError):
            s.generate(folder, password)
        with self.assertRaises(ValueError):
            s.unlock(folder/"key.pem", b"wrong")
        with self.assertRaises(ValueError):
            s.unlock(folder/"key.pub", password)
        self.assertEqual(s.public(s.unlock(folder/"key.pem", password)), raw)
        self.assertEqual((folder/"key.pub").read_bytes(), raw)

    def test_wrong_review_and_roles(self):
        for key, version, digest in [(self.approver, 11, "0"*64), (self.approver, 12, self.digest),
                                     (self.admin, 11, self.digest)]:
            with self.assertRaises(ValueError):
                s.reserve(self.db, self.root, self.head, key, self.message, version, digest)
        with self.assertRaisesRegex(ValueError, "No pending"):
            s.sign(self.db, self.root, self.head, self.signer)
        self.reserve()
        with self.assertRaises(ValueError):
            s.sign(self.db, self.root, self.head, self.approver)
        with self.assertRaises(ValueError):
            s.export(self.db, self.root, self.head, self.folder/"unapproved")

    def test_rotation_blocks_stale_signing_and_same_version(self):
        self.reserve()
        stale = self.head
        replacement = Ed25519PrivateKey.generate()
        self.head, _ = s.change_policy(self.db, self.root, stale, self.admin,
                                       s.public(replacement), s.public(self.approver))
        with self.assertRaisesRegex(ValueError, "Checkpoint"):
            s.sign(self.db, self.root, stale, self.signer)
        with self.assertRaisesRegex(ValueError, "No pending"):
            s.sign(self.db, self.root, self.head, replacement)
        with self.assertRaisesRegex(ValueError, "consumed"):
            self.reserve()
        with self.assertRaisesRegex(ValueError, "Retired"):
            s.change_policy(self.db, self.root, self.head, self.admin,
                            s.public(self.signer), s.public(self.approver))

    def test_one_commit_then_recover_export(self):
        self.reserve()
        def attempt(_):
            try:
                return s.sign(self.db, self.root, self.head, self.signer)[0]
            except ValueError as exc:
                self.assertIn("Checkpoint", str(exc))

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(attempt, range(2)))
        self.assertEqual(results.count(None), 1)
        head = next(x for x in results if x)
        out = self.folder/"release"
        first = s.export(self.db, self.root, head, out)
        with self.assertRaises(FileExistsError):
            s.export(self.db, self.root, head, out)
        self.assertEqual(s.export(self.db, self.root, head, self.folder/"retry"), first)
        self.assertEqual((out/"release.signed").read_bytes(),
                         self.message + self.signer.sign(self.message))
        self.assertEqual((out/"checkpoint.txt").read_text().strip(), head)

    def test_rollback_and_tamper(self):
        self.reserve()
        backup = self.folder/"previous.db"
        backup.write_bytes(self.db.read_bytes())
        head, _ = s.sign(self.db, self.root, self.head, self.signer)
        with self.assertRaisesRegex(ValueError, "Checkpoint"):
            s.export(backup, self.root, head, self.folder/"stale")
        with s.registry.closing(sqlite3.connect(self.db)) as conn:
            conn.execute("DELETE FROM events WHERE seq=2")
            conn.commit()
        with self.assertRaises(ValueError):
            s.export(self.db, self.root, head, self.folder/"tampered")

    def test_disposable_rehearsal(self):
        with redirect_stdout(io.StringIO()) as output:
            s.demo()
        self.assertIn("PASS retired signer refused", output.getvalue())
        self.assertIn("PASS restored audit history", output.getvalue())

    def test_cli_roundtrip(self):
        def run(*argv):
            with patch.object(sys, "argv", ["station", *map(str, argv)]), \
                    patch.object(s, "secret", return_value=b"temporary test passphrase"), \
                    patch("builtins.input", return_value="APPLY"), \
                    patch.object(s, "require_offline") as guard, \
                    redirect_stdout(io.StringIO()) as output:
                s.main()
                guard.assert_called_once()
            return output.getvalue().splitlines()

        def checkpoint(*argv):
            return next(line.split()[1] for line in run(*argv) if line.startswith("Checkpoint "))

        admin, signer, reviewer = [self.folder/n for n in ("admin", "signer", "reviewer")]
        for path in (admin, signer, reviewer):
            run("keygen", path)
        base = self.folder/"cli.db", admin/"key.pub"
        head = checkpoint("policy", *base, "genesis", admin/"key.pem", signer/"key.pub",
                          reviewer/"key.pub", "--initial-floor", 10)
        request = self.folder/"request.bin"
        request.write_bytes(self.message)
        pending = checkpoint("approve", *base, head, reviewer/"key.pem", request, 11, self.digest)
        request.write_bytes(b"replaced")
        final = checkpoint("sign", *base, pending, signer/"key.pem")
        self.assertEqual(checkpoint("audit", *base, final), final)
        output = self.folder/"accepted"
        run("export", *base, final, output)
        self.assertEqual((output/"release.signed").read_bytes()[:-64], self.message)
