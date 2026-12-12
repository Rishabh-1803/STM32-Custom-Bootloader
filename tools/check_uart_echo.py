"""Check STM32F411 USART2 byte echo through a 3.3 V serial bridge."""
import argparse
import binascii
from pathlib import Path
import secrets
import time

import serial


def verify_echo(port, challenge):
    port.reset_input_buffer()
    for index, value in enumerate(challenge):
        expected = bytes([value])
        if port.write(expected) != 1:
            raise OSError(f"Short write at byte {index}")
        received = port.read(1)
        if received != expected:
            actual = received.hex() or "timeout"
            raise OSError(f"Byte {index}: expected {value:02x}, received {actual}")
    if port.read(1):
        raise OSError("Unexpected trailing data")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", help="USB-to-UART bridge port")
    parser.add_argument("--reference", type=Path, help="Echo the original 10,380-byte blink binary")
    args = parser.parse_args()
    try:
        if args.reference:
            challenge = args.reference.read_bytes()
            if len(challenge) != 10380 or binascii.crc32(challenge) != 0x9B8AE0B3:
                parser.error("Expected the original blink image (10380 bytes, CRC32 9B8AE0B3)")
        else:
            challenge = bytes([0, 255, 128, 1, 13, 10]) + secrets.token_bytes(58)
        port = serial.Serial(port=None, baudrate=115200, bytesize=8,
                             parity=serial.PARITY_NONE, stopbits=1,
                             timeout=0.5, write_timeout=1)
        port.dtr = False
        port.rts = False
        port.port = args.port
        with port:
            time.sleep(0.5)
            verify_echo(port, challenge)
    except (OSError, ValueError) as error:
        parser.exit(1, f"FAIL {error}\n")
    result = f"PASS {args.port} echoed {len(challenge)} bytes at 115200 8N1"
    if args.reference:
        result += f" (host CRC32 {binascii.crc32(challenge):08X})"
    print(result)


if __name__ == "__main__":
    main()
