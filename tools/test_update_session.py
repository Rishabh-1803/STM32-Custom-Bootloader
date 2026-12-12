"""Exercise the desktop transfer path without opening a physical serial port."""
import binascii
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import MagicMock, Mock

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from send_firmware import ACK, NAK, CRC, CAN
from sign_image import package, TARGET
from update_session import prepare, transfer


class DesktopTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        key = Ed25519PrivateKey.generate()
        public = ",".join(map(str, key.public_key().public_bytes_raw()))
        self.header = Path(tmp.name) / "key.h"
        self.header.write_text("const uint8_t bench_public_key[32] = {" + public + "};")
        self.path = Path(tmp.name) / "test.signed"
        self.data = package(struct.pack("<II", 0x20020000, TARGET + 9) + bytes(1000), 7, key)
        self.path.write_bytes(self.data)
        self.connect = MagicMock()
        self.port = self.connect.return_value.__enter__.return_value
        self.crc = f"CRC32 {binascii.crc32(self.data):08X} {len(self.data)}\n".encode()

    def run_update(self, *, uart=False, stage=False, save=b"SAVED\n", crc=None):
        job = prepare(self.path, "6", "COM7", uart, stage, self.header)
        self.path.write_bytes(b"file replaced after verification")
        prefix = [bytes([b]) for b in b"F411-YMODEM"] if uart else []
        self.port.read.side_effect = prefix + [CRC, ACK, CRC, NAK, ACK, ACK, ACK, CRC, ACK]
        self.port.readline.side_effect = [self.crc if crc is None else crc, save]
        progress = []
        result = transfer(job, lambda n, size: progress.append((n, size)), Mock(), connect=self.connect)
        self.assertEqual(progress, [(1024, 1088), (1088, 1088)])
        self.connect.return_value.__exit__.assert_called_once()
        return result

    def test_usb_ram_never_saves(self):
        self.assertIn("Flash unchanged", self.run_update())
        self.assertNotIn(b"P", [c.args[0] for c in self.port.write.call_args_list])

    def test_uart_ram_releases_receiver(self):
        self.run_update(uart=True)
        self.port.write.assert_called_with(CAN)

    def test_stage_requires_board_ack(self):
        self.assertIn("Staged only", self.run_update(uart=True, stage=True))
        self.port.write.assert_called_with(b"P")

    def test_lost_ack_is_not_success(self):
        with self.assertRaisesRegex(OSError, "unknown"):
            self.run_update(stage=True, save=b"")

    def test_rejection_is_not_success(self):
        with self.assertRaisesRegex(OSError, "rejected"):
            self.run_update(stage=True, save=b"FAILED\n")

    def test_bad_crc_prevents_save(self):
        with self.assertRaisesRegex(OSError, "Device reported"):
            self.run_update(stage=True, crc=b"CRC32 00000000 1088\n")
        self.assertNotIn(b"P", [c.args[0] for c in self.port.write.call_args_list])

    def test_require_confirmed_version_before_staging(self):
        for current in ("", "seven", "0", "7", "8"):
            with self.subTest(current=current), self.assertRaises(ValueError):
                prepare(self.path, current, stage=True, header=self.header)

    def test_altered_file_is_rejected(self):
        self.path.write_bytes(self.data[:-1] + bytes([self.data[-1] ^ 1]))
        with self.assertRaisesRegex(ValueError, "signature"):
            prepare(self.path, header=self.header)

    def test_require_explicit_port(self):
        with self.assertRaisesRegex(ValueError, "port"):
            transfer(prepare(self.path, header=self.header), Mock(), Mock(), connect=self.connect)
        self.connect.assert_not_called()
