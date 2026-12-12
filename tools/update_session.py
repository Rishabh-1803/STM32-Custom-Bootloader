"""Board-independent preparation and the serial phase of a desktop update."""
from dataclasses import dataclass
from pathlib import Path
import sys

from send_firmware import CAN, verify_usb_transfer
from verify_package import inspect_update
from verify_recovery import PUBLIC_HEADER, load_key
from sign_image import HEADER


def default_header():
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "bench_public_key.h"
    return PUBLIC_HEADER


@dataclass(frozen=True)
class Update:
    data: bytes
    report: str
    port: str
    uart: bool
    stage: bool
    current: int | None

    @property
    def version(self):
        return HEADER.unpack_from(self.data)[2]


def prepare(path, current="", port="", uart=False, stage=False, header=None):
    # Verify the exact bytes that will be sent, even if the file later changes.
    with Path(path).open("rb") as f:
        data = f.read(16385)
    if current and not (current.isascii() and current.isdecimal()):
        raise ValueError("Enter the confirmed version as a positive integer.")
    if stage and not current:
        raise ValueError("Enter the confirmed application version before staging.")
    version = int(current) if current else None
    key = load_key(header or default_header())
    report = inspect_update(data, key, version)
    return Update(data, report, port, uart, stage, version)


def transfer(update, progress, log, *, connect=None):
    if not update.port:
        raise ValueError("Select the board's COM port.")
    if connect is None:
        from serial import Serial
        connect = Serial
    with connect(update.port, 115200, timeout=5, write_timeout=5) as port:
        result = verify_usb_transfer(port, "update.enc" if update.data.startswith(b"F4E1") else "update.signed", update.data,
                                     uart=update.uart, progress=progress)
        log(result)
        if not update.stage:
            if update.uart:
                port.write(CAN)
            return "RAM check passed. Flash unchanged."
        log("Saving candidate to sector 7. Keep power connected.")
        port.write(b"P")
        reply = port.readline().strip()
        if reply == b"FAILED":
            raise OSError("Board rejected the save. Check the trust anchor and board state.")
        if reply != b"SAVED":
            raise OSError("Save status unknown. Verify sector 7 before retrying.")
        return "Staged only. Release KEY and tap RESET to start the trial."
