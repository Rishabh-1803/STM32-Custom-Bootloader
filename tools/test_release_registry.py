"""Offline registry tests with ephemeral identities and independent checkpoints."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import sqlite3
import struct
import tempfile
import unittest

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import release_registry as reg
import release_station as rs


def raw(key):
    return key.public_key().public_bytes_raw()


class RegistryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name)/"offline registry.db"
        self.admin, self.approver, self.signer = [Ed25519PrivateKey.generate() for _ in range(3)]
        self.root = raw(self.admin)
        self.policy = dict(signer=raw(self.signer).hex(), approver=raw(self.approver).hex(),
                           last_approved=10, retired=[])
        self.head = "0"*64
        self.head, _ = self.apply(self.rotate(self.policy))

    def rotate(self, policy):
        message = reg.statement(self.root, self.head, policy)
        return dict(kind="policy", policy=policy, signature=self.admin.sign(message).hex())

    def apply(self, event=None):
        head, ledger = reg.transact(self.db, self.root, self.head, event)
        return head, ledger.policy

    @staticmethod
    def reservation(release):
        return dict(kind="reserve", request=release["signed"][:-128],
                    approval=release["audit"]["approval_hex"])

    def reserve(self, release):
        self.head, _ = self.apply(self.reservation(release))

    def release(self, version=11, code=b"demo"):
        image = struct.pack("<II", 0x20020000, rs.TARGET+9) + code
        msg = rs.request(image, version)
        approval = self.approver.sign(rs.authorization(msg, self.policy))
        data, audit = rs.assemble(msg, self.policy, approval, self.signer.sign(msg))
        return dict(kind="release", signed=data.hex(), audit=audit)

    def test_concurrent_accept_has_one_winner(self):
        release = self.release()
        self.reserve(release)

        def accept(_):
            try:
                return self.apply(release)
            except ValueError as error:
                self.assertIn("Checkpoint", str(error))
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(accept, range(2)))
        self.assertEqual(results.count(None), 1)
        self.head, _ = next(x for x in results if x)
        self.assertEqual(self.apply()[1]["last_approved"], 11)
        with self.assertRaises(ValueError):
            self.apply(self.release())

    def test_retirement_and_lost_signer_recovery(self):
        stale = self.release()
        next_key = Ed25519PrivateKey.generate()
        rotated = dict(self.policy, signer=raw(next_key).hex(), retired=[self.policy["signer"]])
        with self.assertRaises(ValueError):
            self.apply(self.rotate(dict(rotated, retired=[])))
        with self.assertRaises(ValueError):
            self.apply(self.rotate(dict(rotated, last_approved=0)))
        self.head, self.policy = self.apply(self.rotate(rotated))
        with self.assertRaises(InvalidSignature):
            self.apply(stale)
        self.signer = next_key
        release = self.release()
        self.reserve(release)
        self.head, _ = self.apply(release)
        self.assertEqual(self.apply()[1]["retired"], rotated["retired"])

    def test_bad_audit_and_policy_do_not_commit(self):
        event = self.release()
        event["audit"]["version"] = 999
        with self.assertRaises(ValueError):
            self.apply(event)
        rotation = self.rotate(self.policy)
        rotation["signature"] = "00"*64
        with self.assertRaises(InvalidSignature):
            self.apply(rotation)
        self.assertEqual(self.apply(), (self.head, self.policy))

    def test_checkpoint_detects_history_loss_and_restores_archive(self):
        old = self.db.with_suffix(".old")
        good = self.db.with_suffix(".backup")
        shutil.copyfile(self.db, old)
        release = self.release()
        self.reserve(release)
        self.head, _ = self.apply(release)
        shutil.copyfile(self.db, good)
        shutil.copyfile(old, self.db)
        with self.assertRaises(ValueError):
            self.apply()
        shutil.copyfile(good, self.db)
        self.assertEqual(self.apply()[1]["last_approved"], 11)
        db = sqlite3.connect(self.db)
        with db:
            db.execute("DELETE FROM events WHERE seq=1")
        db.close()
        with self.assertRaises(ValueError):
            self.apply()

    def test_competing_approved_images_reserve_one_before_signing(self):
        submissions = [self.reservation(self.release(code=c)) for c in (b"first", b"other")]

        def submit(event):
            try:
                return self.apply(event)[0]
            except ValueError as exc:
                self.assertIn("Checkpoint", str(exc))

        with ThreadPoolExecutor(2) as pool:
            heads = list(pool.map(submit, submissions))
        self.assertEqual(heads.count(None), 1)
        winner = 1 - heads.index(None)
        self.head = heads[winner]
        _, ledger = reg.transact(self.db, self.root, self.head)
        self.assertEqual(ledger.pending.hex(), submissions[winner]["request"])
        self.assertEqual(ledger.policy["last_approved"], 10)
        with self.assertRaisesRegex(ValueError, "pending"):
            self.apply(submissions[1-winner])

    def test_requires_exact_reservation_and_approval(self):
        approved = self.release()
        with self.assertRaisesRegex(ValueError, "No pending"):
            self.apply(approved)
        with self.assertRaises(InvalidSignature):
            self.apply(dict(self.reservation(approved), approval="00"*64))
        self.reserve(approved)
        with self.assertRaisesRegex(ValueError, "does not match"):
            self.apply(self.release(code=b"also approved"))
        with self.assertRaisesRegex(ValueError, "does not match"):
            self.apply(self.release(version=12))
        self.head, self.policy = self.apply(approved)
        self.assertEqual(self.policy["last_approved"], 11)
        _, ledger = reg.transact(self.db, self.root, self.head)
        self.assertIsNone(ledger.pending)
        self.reserve(self.release(version=12))

    def test_rotation_cancels_and_consumes_reserved_version(self):
        self.reserve(self.release())
        new = Ed25519PrivateKey.generate()
        policy = dict(self.policy, signer=raw(new).hex(), retired=[self.policy["signer"]])
        self.head, self.policy = self.apply(self.rotate(policy))
        self.signer = new
        _, ledger = reg.transact(self.db, self.root, self.head)
        self.assertIsNone(ledger.pending)
        self.assertEqual(ledger.policy["last_approved"], 10)
        with self.assertRaisesRegex(ValueError, "retired"):
            self.reserve(self.release())
        self.reserve(self.release(version=12))

    def test_legacy_release_only_during_replay(self):
        ledger = reg.Ledger(policy=self.policy)
        ledger.record(self.root, self.head, self.release(), replay=True)
        self.assertEqual(ledger.policy["last_approved"], 11)
        self.policy = ledger.policy
        with self.assertRaisesRegex(ValueError, "No pending"):
            ledger.record(self.root, self.head, self.release(version=12))

    def test_role_separation(self):
        with self.assertRaises(ValueError):
            self.rotate(dict(self.policy, signer=self.root.hex()))
        with self.assertRaises(ValueError):
            self.rotate(dict(self.policy, approver=self.root.hex()))
        with self.assertRaises(ValueError):
            self.rotate(dict(self.policy, retired=["f0"]))
