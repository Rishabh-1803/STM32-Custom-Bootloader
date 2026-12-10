"""Send one firmware binary to a YMODEM-CRC receiver over a serial port."""
import argparse
import binascii
from pathlib import Path

ACK, NAK, CAN, CRC = b"\x06", b"\x15", b"\x18", b"C"


def packet(number, payload):
    if len(payload) not in (128, 1024):
        raise ValueError("Invalid YMODEM block length")
    prefix = 1 if len(payload) == 128 else 2
    crc = binascii.crc_hqx(payload, 0)
    return bytes((prefix, number, number ^ 255)) + payload + crc.to_bytes(2, "big")


def response(port):
    reply = port.read(1)
    if reply == CAN:
        raise OSError("Transfer cancelled by receiver")
    return reply


def send_block(port, data):
    for _ in range(10):
        port.write(data)
        if response(port) == ACK:
            return
    raise OSError("Receiver did not acknowledge block")


def send_image(port, name, image):
    metadata = name.encode("ascii") + b"\0" + str(len(image)).encode("ascii") + b"\0"
    if not image or len(metadata) > 128:
        raise ValueError("Expected a nonempty image with a short ASCII filename")
    if response(port) != CRC:
        raise OSError("Receiver did not request YMODEM-CRC")
    send_block(port, packet(0, metadata.ljust(128, b"\0")))
    if response(port) != CRC:
        raise OSError("Receiver did not request firmware data")
    for index, offset in enumerate(range(0, len(image), 1024), start=1):
        chunk = image[offset:offset + 1024]
        width = 128 if len(chunk) <= 128 else 1024
        send_block(port, packet(index % 256, chunk.ljust(width, b"\x1a")))
    send_block(port, b"\x04")
    if response(port) != CRC:
        raise OSError("Receiver did not request end of batch")
    send_block(port, packet(0, bytes(128)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port")
    parser.add_argument("image", type=Path)
    args = parser.parse_args()
    try:
        import serial
        image = args.image.read_bytes()
        with serial.Serial(args.port, 115200, timeout=5, write_timeout=5) as port:
            send_image(port, args.image.name, image)
    except (ValueError, OSError, ImportError) as exc:
        parser.exit(1, f"{exc}\n")
    print(f"Receiver acknowledged {len(image)} bytes")
