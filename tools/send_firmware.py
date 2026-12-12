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


def send_image(port, name, image, *, progress=None):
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
        if progress is not None:
            progress(offset + len(chunk), len(image))
    send_block(port, b"\x04")
    if response(port) != CRC:
        raise OSError("Receiver did not request end of batch")
    send_block(port, packet(0, bytes(128)))


def verify_usb_transfer(port, name, image, *, uart=False, progress=None):
    if uart:
        for index, byte in enumerate(b"F411-YMODEM", start=1):
            expected = bytes([byte])
            port.write(expected)
            received = port.read(1)
            if received != expected:
                actual = received.hex() or "timeout"
                raise OSError(f"UART handshake byte {index}: expected {byte:02x}, got {actual}")
        port.write(b"\r")
    else:
        port.write(b"U")
    send_image(port, name, image, progress=progress)
    expected = f"CRC32 {binascii.crc32(image):08X} {len(image)}"
    reported = port.readline().decode("ascii").strip()
    if reported != expected:
        raise OSError(f"Device reported {reported!r}, expected {expected!r}")
    return expected


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port")
    parser.add_argument("image", type=Path)
    parser.add_argument("--uart", action="store_true", help="select the USART2 handshake")
    parser.add_argument("--persist", action="store_true", help="save the verified image in flash sector 7")
    args = parser.parse_args()
    try:
        import serial
        image = args.image.read_bytes()
        with serial.Serial(args.port, 115200, timeout=5, write_timeout=5) as port:
            result = verify_usb_transfer(port, args.image.name, image, uart=args.uart)
            if args.persist:
                port.write(b"P")
                if port.readline().strip() != b"SAVED":
                    raise OSError("Flash staging was not confirmed")
                print("Flash staging verified")
            elif args.uart:
                port.write(CAN)
    except (ValueError, OSError, ImportError) as exc:
        parser.exit(1, f"{exc}\n")
    transport = "UART" if args.uart else "USB"
    print(f"{transport} transfer verified: {result}")
