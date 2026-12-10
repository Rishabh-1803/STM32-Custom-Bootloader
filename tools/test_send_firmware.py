import unittest
from unittest.mock import Mock

from send_firmware import ACK, CAN, CRC, NAK, packet, send_image


class SenderTests(unittest.TestCase):
    def test_packets_and_retries(self):
        port = Mock()
        port.read.side_effect = [CRC, ACK, CRC, NAK, ACK, ACK, NAK, ACK, CRC, ACK]
        image = bytes(range(256)) * 4 + b"x"
        send_image(port, "app.bin", image)
        frames = [call.args[0] for call in port.write.call_args_list]
        self.assertEqual(frames[0][3:16], b"app.bin\x001025\x00")
        self.assertEqual(frames[1], frames[2])
        self.assertEqual(frames[2][:3], bytes((2, 1, 254)))
        self.assertEqual(frames[2][3:-2], image[:1024])
        self.assertEqual(frames[3][3:-2], b"x" + b"\x1a" * 127)
        self.assertEqual(frames[4:6], [b"\x04", b"\x04"])
        self.assertEqual(frames[-1], packet(0, bytes(128)))

    def test_receiver_cancellation(self):
        port = Mock()
        port.read.side_effect = [CRC, CAN]
        with self.assertRaisesRegex(OSError, "cancelled"):
            send_image(port, "app.bin", b"x")

    def test_missing_receiver(self):
        port = Mock()
        port.read.return_value = b""
        with self.assertRaisesRegex(OSError, "did not request"):
            send_image(port, "app.bin", b"x")
        port.write.assert_not_called()


if __name__ == "__main__":
    unittest.main()
