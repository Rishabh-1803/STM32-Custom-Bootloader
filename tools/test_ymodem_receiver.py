"""Run the production C receiver as a byte stream against the Python sender."""
import binascii
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from send_firmware import ACK, CRC, NAK, packet, verify_usb_transfer

ROOT = Path(__file__).resolve().parents[1]


class ReceiverPort:
    def __init__(self, exe):
        self.process = subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.buffer = bytearray()

    def write(self, data):
        self.process.stdin.write(data.hex().encode() + b"\n")
        self.process.stdin.flush()
        self.buffer.extend(bytes.fromhex(self.process.stdout.readline().decode()))

    def read(self, n):
        result = self.buffer[:n]
        del self.buffer[:n]
        return bytes(result)

    def readline(self):
        return self.read(len(self.buffer))

    def close(self):
        self.process.stdin.close()
        self.process.wait(timeout=5)
        self.process.stdout.close()


@unittest.skipUnless(shutil.which("gcc"), "host GCC required")
class ReceiverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.exe = Path(cls.folder.name) / "receiver.exe"
        harness = Path(cls.folder.name) / "stream.c"
        harness.write_text(r"""
#include <stdio.h>
#include "ymodem_receiver.h"
int main(void) {
    char line[2200];
    ymodem_reset();
    while (fgets(line, sizeof line, stdin)) {
        for (unsigned i = 0; line[i] && line[i] != '\n'; i += 2) {
            unsigned byte;
            if (sscanf(line + i, "%2x", &byte) != 1) return 1;
            uint8_t reply[YMODEM_REPLY_MAX];
            size_t n = ymodem_feed((uint8_t)byte, reply);
            for (size_t j = 0; j < n; ++j) printf("%02x", reply[j]);
        }
        puts("");
        fflush(stdout);
    }
}
""")
        core = ROOT / "Bootloader/Core"
        subprocess.run(["gcc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                        "-I", core / "Inc", harness, core / "Src/ymodem_frame.c",
                        core / "Src/ymodem_receiver.c", "-o", cls.exe], check=True)

    def setUp(self):
        self.port = ReceiverPort(self.exe)
        self.addCleanup(self.port.close)

    def test_transfer_and_restart(self):
        for data in (bytes(range(251))*42, b"second image"):
            result = verify_usb_transfer(self.port, "app.bin", data)
            self.assertEqual(result, f"CRC32 {binascii.crc32(data):08X} {len(data)}")

    def test_retries(self):
        def exchange(frame, reply):
            self.port.write(frame)
            self.assertEqual(self.port.readline(), reply)
        exchange(b"U", CRC)
        exchange(packet(0, b"app\x001\x00".ljust(128, b"\0")), ACK + CRC)
        exchange(b"\x04", NAK)
        data = packet(1, bytes(128))
        exchange(data[:-1] + bytes([data[-1] ^ 1]), NAK)
        exchange(packet(2, bytes(128)), NAK)
        exchange(data, ACK)
        exchange(data, ACK)
        exchange(b"\x04", ACK + CRC)
        exchange(packet(0, bytes(128)), ACK + b"CRC32 D202EF8D 1\n")

    def test_staging_capacity_and_recovery(self):
        image = bytes(range(256)) * 64
        with self.assertRaisesRegex(OSError, "cancelled"):
            verify_usb_transfer(self.port, "large.bin", image + b"x")
        self.assertEqual(verify_usb_transfer(self.port, "full.bin", image),
                         f"CRC32 {binascii.crc32(image):08X} {len(image)}")
