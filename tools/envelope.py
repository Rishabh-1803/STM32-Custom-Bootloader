"""F4E1 development transport envelope. The ordinary signed package stays intact."""
import os
import struct
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305

FORMAT = struct.Struct("<4sIII12s")
MAGIC = b"F4E1"
EXTRA = FORMAT.size + 16 + 64


def wrap(signed, signing_key, transport_key):
    if not 88 <= len(signed) <= 16384 - EXTRA:
        raise ValueError("Encrypted update requires an application of 8..16196 bytes")
    magic, address, version, size = struct.unpack_from("<4sIII", signed)
    if magic != b"F411" or address != 0x08010000 or not version or size != len(signed) - 80:
        raise ValueError("Invalid inner header")
    signing_key.public_key().verify(signed[-64:], signed[:-64])
    nonce = os.urandom(12)
    header = FORMAT.pack(MAGIC, address, version, len(signed), nonce)
    body = header + ChaCha20Poly1305(transport_key).encrypt(nonce, signed, header)
    return body + signing_key.sign(body)


def authenticate(data, public):
    if not 88 + EXTRA <= len(data) <= 16384:
        raise ValueError("Invalid encrypted length")
    magic, address, version, length, _ = FORMAT.unpack_from(data)
    if magic != MAGIC or address != 0x08010000 or not version or length != len(data) - EXTRA:
        raise ValueError("Invalid encrypted header")
    try:
        public.verify(data[-64:], data[:-64])
    except InvalidSignature as exc:
        raise ValueError("Invalid envelope signature") from exc
    return version
