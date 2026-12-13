/* Host-only finite one-time storage model. No device addresses or write APIs. */
enum { BLOCKS = 16, WORDS = 8 };
static struct {
    uint32_t data[BLOCKS][WORDS];
    uint8_t lock[BLOCKS];
} journal;
static int read_error, write_error;

static void encode(uint32_t *out, uint32_t slot, uint32_t previous, uint32_t next)
{
    out[0] = 0x314c4642; /* BFL1 */
    out[1] = slot;
    out[2] = previous;
    out[3] = next;
    for (unsigned i = 0; i < 4; ++i)
        out[4+i] = ~out[i];
}

/* Only test setup can reset the model or provision its initial record. */
static void provision(void)
{
    memset(&journal, 0xff, sizeof journal);
    encode(journal.data[0], 0, 0, 1);
    journal.lock[0] = 0;
}

static int scan(uint32_t *value, unsigned *free_slot)
{
    uint32_t floor = 0;
    unsigned end = 0;
    if (read_error || journal.lock[0] != 0)
        return 0;
    for (unsigned i = 0; i < BLOCKS; ++i) {
        const uint32_t *block = journal.data[i];
        if (journal.lock[i] == 0xff) {
            /* Torn, unlocked data consumes a slot but cannot commit. */
            for (unsigned j = 0; j < WORDS; ++j)
                if (block[j] != UINT32_MAX)
                    end = i+1;
            continue;
        }
        if (journal.lock[i] != 0 || block[3] <= floor)
            return 0;
        uint32_t expected[WORDS];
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
    return scan(&actual, &slot) && actual == expected && slot < BLOCKS;
}

int floor_advance(uint32_t expected, uint32_t next)
{
    uint32_t actual, data[WORDS];
    unsigned slot;
    if (!scan(&actual, &slot) || actual != expected || next <= expected || slot >= BLOCKS)
        return 0;
    assert(WORD(TRIAL_FLAG) == TRIED && WORD(HEALTH_FLAG) == HEALTHY);
    assert(valid(BACKUP) && active_matches(BACKUP));
    if (write_error)
        return write_error == 2; /* False success must fail readback. */
    encode(data, slot, expected, next);
    for (unsigned i = 0; i < WORDS; ++i) {
        assert(journal.data[slot][i] == UINT32_MAX && journal.lock[slot] == 0xff);
        journal.data[slot][i] = data[i];
        checkpoint();
    }
    if (memcmp(journal.data[slot], data, sizeof data))
        return 0;
    journal.lock[slot] = 0;
    checkpoint();
    return 1;
}

static uint32_t current_floor(void)
{
    uint32_t value;
    assert(floor_read(&value));
    return value;
}
