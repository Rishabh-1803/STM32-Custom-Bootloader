"""Check STM32F411 USART2 byte echo through a 3.3 V serial bridge."""
import argparse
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
    args = parser.parse_args()
    challenge = bytes([0, 255, 128, 1, 13, 10]) + secrets.token_bytes(58)
    try:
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
    print(f"PASS {args.port} echoed {len(challenge)} bytes at 115200 8N1")


if __name__ == "__main__":
    main()
