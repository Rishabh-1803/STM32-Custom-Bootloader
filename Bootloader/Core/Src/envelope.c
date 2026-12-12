#include "envelope.h"
#include "monocypher.h"
#include "monocypher-ed25519.h"
#include "signed_image.h"
#include <string.h>

static uint32_t le32(const uint8_t *p)
{
    return p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

uint32_t envelope_open(uint8_t *out, const uint8_t *wire, uint32_t length,
                       const uint8_t public_key[32], const uint8_t transport_key[32],
                       uint32_t *crc)
{
    enum { HEADER = 28, EXTRA = HEADER + 16 + 64 };
    if (length < EXTRA + 88 || length > 16384 || memcmp(wire, "F4E1", 4) ||
        le32(wire + 12) != length - EXTRA ||
        crypto_ed25519_check(wire + length - 64, public_key, wire, length - 64))
        return 0;
    const uint32_t n = length - EXTRA;
    crypto_aead_ctx context;
    crypto_aead_init_ietf(&context, transport_key, wire + 16);
    int failed = crypto_aead_read(&context, out, wire + HEADER + n, wire, HEADER,
                                  wire + HEADER, n);
    crypto_wipe(&context, sizeof context);
    if (failed || !signed_image_valid(out, n, public_key) || memcmp(wire + 4, out + 4, 8)) {
        crypto_wipe(out, n);
        return 0;
    }
    uint32_t sp = le32(out + 16), pc = le32(out + 20);
    if (sp <= 0x20000000U || sp > 0x20020000U || (sp & 7U) ||
        !(pc & 1U) || (pc & ~1U) < 0x08010000U || (pc & ~1U) >= 0x08010000U + n - 80U) {
        crypto_wipe(out, n);
        return 0;
    }
    /* STG1 stores the signed inner record, so its CRC differs from the wire CRC. */
    uint32_t value = UINT32_MAX;
    for (uint32_t i = 0; i < n; ++i) {
        value ^= out[i];
        for (int bit = 0; bit < 8; ++bit)
            value = (value >> 1) ^ ((value & 1U) ? 0xedb88320U : 0U);
    }
    *crc = ~value;
    return n;
}
