/* Opt-in append-only version journal. Storage comes from the platform. */
#include "version_floor.h"
#ifdef F411_VERSION_FLOOR
#include <string.h>

static void encode(uint32_t *out, uint32_t slot, uint32_t previous, uint32_t next)
{
    out[0] = 0x314c4642; /* BFL1 */
    out[1] = slot;
    out[2] = previous;
    out[3] = next;
    for (unsigned i = 0; i < 4; ++i)
        out[4+i] = ~out[i];
}

static int scan(uint32_t *value, unsigned *free_slot)
{
    uint32_t floor = 0;
    unsigned end = 0;
    for (unsigned i = 0; i < FLOOR_BLOCKS; ++i) {
        uint32_t block[FLOOR_WORDS];
        uint8_t lock;
        if (!floor_store_read(i, block, &lock) || (i == 0 && lock != 0))
            return 0;
        if (lock == 0xff) {
            /* Torn, unlocked data consumes a slot but cannot commit. */
            for (unsigned j = 0; j < FLOOR_WORDS; ++j)
                if (block[j] != UINT32_MAX)
                    end = i+1;
            continue;
        }
        if (lock != 0 || block[3] <= floor)
            return 0;
        uint32_t expected[FLOOR_WORDS];
        encode(expected, i, floor, block[3]);
        if (memcmp(block, expected, sizeof expected))
            return 0;
        floor = block[3];
        end = i+1;
    }
    *value = floor;
    *free_slot = end;
    return 1;
}

int floor_read(uint32_t *value)
{
    unsigned slot;
    return scan(value, &slot);
}

int floor_has_capacity(uint32_t expected)
{
    uint32_t actual;
    unsigned slot;
    return scan(&actual, &slot) && actual == expected && slot < FLOOR_BLOCKS;
}

int floor_advance(uint32_t expected, uint32_t next)
{
    uint32_t actual, data[FLOOR_WORDS];
    unsigned slot;
    if (!scan(&actual, &slot) || actual != expected || next <= expected || slot >= FLOOR_BLOCKS)
        return 0;
    encode(data, slot, expected, next);
    for (unsigned i = 0; i < FLOOR_WORDS; ++i) {
        if (!floor_store_write(slot, i, data[i]))
            return 0;
    }
    uint32_t written[FLOOR_WORDS];
    uint8_t lock;
    if (!floor_store_read(slot, written, &lock) || lock != 0xff ||
        memcmp(written, data, sizeof data))
        return 0;
    return floor_store_lock(slot) && floor_read(&actual) && actual == next;
}
#endif
