#include "signed_image.h"
#include "monocypher-ed25519.h"
#include <string.h>

static uint32_t little32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

int signed_image_valid(const uint8_t *data, size_t length, const uint8_t key[32])
{
    if (length < 88 || length > 16384 || memcmp(data, "F411", 4) ||
        little32(data + 4) != 0x08010000U || !little32(data + 8) ||
        little32(data + 12) != length - 80)
        return 0;
    return crypto_ed25519_check(data + length - 64, key, data, length - 64) == 0;
}
