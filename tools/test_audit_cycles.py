"""Join controller observations with independently captured SWD fixtures."""
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import Mock

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from audit_cycles import audit
from observe_cycles import observe
from sign_image import TARGET, package
from test_observe_cycles import BASE, TRACE
from test_verify_recovery import record


class EvidenceTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        key = Ed25519PrivateKey.generate()
        image = struct.pack("<II", 0x20020000, TARGET+9)+b"test"
        self.data = package(image, 10, key)
        self.key = key.public_key()
        self.log = root/"events.jsonl"
        self.before, self.after = root/"before", root/"after"
        for slot in (self.before, self.after):
            slot.mkdir()
            (slot/"active.bin").write_bytes(image)
            for name in ("backup.bin", "candidate.bin"):
                (slot/name).write_bytes(record(self.data))
            (slot/"flags.bin").write_bytes(struct.pack("<II", 0x54524931, 0x4F4B4131))
        port = Mock()
        port.readline.return_value = b"F411-RELAY-1\n"
        port.read_until.side_effect = [(f+"\n").encode() for f in (BASE, TRACE)]
        rows = [dict(event="start", version=10, count=1, interval_ms=20,
                     package_sha256=hashlib.sha256(self.data).hexdigest())]
        observe(port, 1, lambda event, **kw: rows.append(dict(event=event, **kw)))
        rows.append(dict(event="finished"))
        self.log.write_text("".join(json.dumps(row)+"\n" for row in rows))

    def test_combined(self):
        report = audit(self.data, self.log, self.before, self.after, self.key)
        self.assertEqual(report["observations"][0]["rail_low_samples"], 100)
        self.assertEqual(report["cycles"], 1)

    def test_duplicate_capture_or_corrupt_result(self):
        with self.assertRaises(ValueError):
            audit(self.data, self.log, self.before, self.before, self.key)
        (self.after/"active.bin").write_bytes(b"broken")
        with self.assertRaises(ValueError):
            audit(self.data, self.log, self.before, self.after, self.key)

    def test_mismatched_reference_version(self):
        self.log.write_text(self.log.read_text().replace('"version": 10', '"version": 8'))
        with self.assertRaises(ValueError):
            audit(self.data, self.log, self.before, self.after, self.key)
