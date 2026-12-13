"""Disposable keys only. Exercise the offline handoff and policy changes."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.exceptions import InvalidSignature

import release_station as rs


def public(key):
    return key.public_key().public_bytes_raw().hex()


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.a = Ed25519PrivateKey.generate()
        self.s = Ed25519PrivateKey.generate()
        self.p = dict(approver=public(self.a), signer=public(self.s),
                      retired=[], last_approved=10)
        self.image = struct.pack("<II", 0x20020000, rs.TARGET + 9) + b"test"
        self.msg = rs.request(self.image, 11)
        self.ok = self.a.sign(rs.authorization(self.msg, self.p))
        self.sig = self.s.sign(self.msg)

    def test_rotation_recovery_and_retirement(self):
        fresh = Ed25519PrivateKey.generate()
        updated = dict(self.p, signer=public(fresh), retired=[public(self.s)])
        with self.assertRaises(ValueError):
            rs.authorization(self.msg, dict(self.p, retired=updated["retired"]))
        with self.assertRaises(InvalidSignature):
            rs.approve_check(self.msg, updated, self.ok)
        approval = self.a.sign(rs.authorization(self.msg, updated))
        with self.assertRaises(ValueError):
            rs.assemble(self.msg, updated, approval, self.sig)
        signed, audit = rs.assemble(self.msg, updated, approval, fresh.sign(self.msg))
        self.assertEqual(audit["package_sha256"], rs.digest(signed))
        self.assertEqual(rs.verify_package(signed, fresh.public_key()), (11, self.image))
        with self.assertRaises(ValueError):
            rs.verify_package(signed, self.s.public_key())

    def test_rejects_mixed_roles_replay_and_bad_images(self):
        dev = rs.load_key(rs.PUBLIC_HEADER).public_bytes_raw().hex()
        for patch in [dict(approver=public(self.s)), dict(signer=dev), dict(approver=dev),
                      dict(retired=[public(self.a)]), dict(last_approved=11)]:
            with self.assertRaises(ValueError):
                rs.authorization(self.msg, dict(self.p, **patch))
        with self.assertRaises(ValueError):
            rs.request(bytes(32), 11)
        with self.assertRaises(ValueError):
            rs.authorization(b"FAKE"+self.msg[4:], self.p)

    def test_approval_binds_exact_bytes(self):
        for msg in [rs.request(self.image, 12), self.msg[:-1]+b"!"]:
            with self.assertRaises(InvalidSignature):
                rs.approve_check(msg, self.p, self.ok)

    def test_command_handoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def run(*args, fail=False):
                result = subprocess.run([sys.executable, "-B", rs.__file__, *args],
                                        cwd=root, capture_output=True)
                self.assertEqual(result.returncode, int(fail), result.stderr)
            (root/"app").write_bytes(self.image)
            (root/"policy").write_text(json.dumps(self.p))
            run("prepare", "11", "app", "request")
            run("statement", "request", "policy", "review")
            (root/"approval").write_bytes(self.a.sign((root/"review").read_bytes()))
            run("authorize", "request", "policy", "approval", "approved")
            (root/"sig").write_bytes(self.s.sign((root/"approved").read_bytes()))
            args = ("assemble", "request", "policy", "approval", "sig", "release")
            run(*args)
            run(*args, fail=True)
            self.assertEqual((root/"release/release.signed").read_bytes(), self.msg+self.sig)
            audit = json.loads((root/"release/audit.json").read_text())
            self.assertEqual(audit["approval_hex"], self.ok.hex())
