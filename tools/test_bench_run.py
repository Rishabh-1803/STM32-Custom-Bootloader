"""Check relay gating and RAM-only transfer policy without hardware."""
from argparse import Namespace
import binascii
import sys
import unittest
from unittest.mock import MagicMock, Mock, patch

from bench_run import cycles, run
from send_firmware import ACK, CRC
from update_session import Update


class BenchTests(unittest.TestCase):
    def test_wrong_device_cannot_cycle(self):
        port = Mock()
        port.readline.return_value = b"other\n"
        with self.assertRaises(OSError):
            cycles(port, 1, Mock())
        port.write.assert_called_once_with(b"ID?\n")

    def test_lost_ack_stops_without_retry(self):
        port = Mock()
        port.readline.side_effect = [b"F411-RELAY-1\n", b"CUT REQUESTED\n", b""]
        with self.assertRaises(OSError):
            cycles(port, 3, Mock())
        self.assertEqual(port.write.call_count, 2)

    def test_cycle_does_not_claim_boot(self):
        port = Mock()
        port.readline.side_effect = [b"F411-RELAY-1\r\n", b"CUT REQUESTED\n", b"SEQUENCE ENDED\n"] * 2
        log = Mock()
        cycles(port, 2, log)
        self.assertEqual([c.args[0] for c in port.write.call_args_list], [b"ID?\n", b"CYCLE 2000\n"] * 2)
        log.assert_called_with("controller_sequence_ended", index=2, boot_verified=False)

    def test_ram_only(self):
        job = Update(b"abc", "test", "mock", False, False, None)
        args = Namespace(phase="ram", package="sample", port="mock", uart=False, count=2)
        fake = MagicMock()
        port = fake.Serial.return_value.__enter__.return_value
        port.read.side_effect = [CRC, ACK, CRC, ACK, ACK, CRC, ACK] * 2
        port.readline.return_value = f"CRC32 {binascii.crc32(job.data):08X} 3\n".encode()
        with patch.dict(sys.modules, {"serial": fake}), patch("bench_run.prepare", return_value=job):
            self.assertIn("PASS 2", run(args, Mock()))
        self.assertNotIn(b"P", [c.args[0] for c in port.write.call_args_list])
