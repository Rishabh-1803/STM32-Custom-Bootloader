"""Cross-check firmware frame validation against the host sender."""
import ctypes
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from send_firmware import packet

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which("gcc"), "host GCC required")
class FrameValidation(unittest.TestCase):
    def test_against_sender_and_malformed_frames(self):
        with tempfile.TemporaryDirectory() as folder:
            library = Path(folder) / "frame.dll"
            subprocess.run(["gcc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                            "-shared", "-fPIC", "-I", str(ROOT / "Bootloader/Core/Inc"),
                            str(ROOT / "Bootloader/Core/Src/ymodem_frame.c"),
                            "-o", str(library)], check=True)
            # Run in a child so Windows releases the DLL before directory cleanup.
            cases = []
            for size in (128, 1024):
                frame = packet(255, bytes(i % 251 for i in range(size)))
                cases.append((frame, True))
                for index in (0, 2, 3, len(frame) - 1):
                    damaged = bytearray(frame)
                    damaged[index] ^= 4
                    cases.append((bytes(damaged), False))
                cases.extend([(frame[:-1], False), (frame + b"x", False)])
            import sys
            subprocess.run([sys.executable, __file__, str(library)],
                           input="".join(f"{int(ok)} {data.hex()}\n" for data, ok in cases),
                           text=True, check=True)


if __name__ == "__main__":
    import sys
    validate = ctypes.CDLL(sys.argv[1]).ymodem_frame_valid
    validate.argtypes = (ctypes.c_char_p, ctypes.c_size_t)
    validate.restype = ctypes.c_bool
    for line in sys.stdin:
        expected, data = line.split()
        frame = bytes.fromhex(data)
        if validate(frame, len(frame)) != bool(int(expected)):
            sys.exit("Unexpected frame validation result")
