"""Check binary boundaries with the same package format used on the bench."""
import struct
import unittest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from build_firmware import check_image
from sign_image import package, TARGET


def image(size, origin=TARGET):
    return struct.pack("<II", 0x20020000, origin + 9) + bytes(size - 8)


class FirmwareBudgetTests(unittest.TestCase):
    def test_largest_signed_update(self):
        app = image(16304)
        signed = package(app, 1, Ed25519PrivateKey.generate())
        self.assertEqual(len(signed), 16384)
        self.assertEqual(check_image("App_Blink", app, 1024)["flash_bytes"], len(app))
        with self.assertRaisesRegex(ValueError, "signed package"):
            check_image("App_Blink", image(16305), 1024)

    def test_loader_slot_and_ram(self):
        loader = image(65536, 0x08000000)
        report = check_image("Bootloader", loader, 131072)
        self.assertEqual(report["slot_free_bytes"], 0)
        self.assertEqual(report["ram_unallocated_bytes"], 0)
        with self.assertRaisesRegex(ValueError, "slot"):
            check_image("Bootloader", loader + b"x", 1024)
        with self.assertRaisesRegex(ValueError, "RAM"):
            check_image("Bootloader", loader, 131073)

    def test_reject_mislinked_and_malformed_vectors(self):
        for reset in (0x08000009, TARGET + 8, TARGET + 17, TARGET + 1):
            with self.subTest(reset=reset), self.assertRaisesRegex(ValueError, "reset vector"):
                check_image("App_Blink", struct.pack("<II", 0x20020000, reset) + bytes(8), 1024)
        with self.assertRaisesRegex(ValueError, "stack"):
            check_image("App_Blink", bytes(16), 1024)
