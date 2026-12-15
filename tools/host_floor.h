/* Host-only finite one-time storage model. No device access. */
enum { BLOCKS = FLOOR_BLOCKS, WORDS = FLOOR_WORDS };
static struct {
    uint32_t data[BLOCKS][WORDS];
    uint8_t lock[BLOCKS];
} journal;
static int read_error, write_error;

/* Only test setup can reset the model or provision its initial record. */
static void provision(void)
{
    memset(&journal, 0xff, sizeof journal);
    const uint32_t initial[WORDS] = {
        0x314c4642U, 0, 0, 1, ~0x314c4642U, ~0U, ~0U, ~1U
    };
    memcpy(journal.data[0], initial, sizeof initial);
    journal.lock[0] = 0;
}

int floor_store_read(unsigned slot, uint32_t words[WORDS], uint8_t *lock)
{
    assert(slot < BLOCKS);
    if (read_error)
        return 0;
    memcpy(words, journal.data[slot], sizeof journal.data[slot]);
    *lock = journal.lock[slot];
    return 1;
}

int floor_store_write(unsigned slot, unsigned index, uint32_t word)
{
    assert(slot > 0 && slot < BLOCKS && index < WORDS);
    assert(WORD(TRIAL_FLAG) == TRIED && WORD(HEALTH_FLAG) == HEALTHY);
    assert(journal.data[slot][index] == UINT32_MAX && journal.lock[slot] == 0xff);
    if (!index)
        assert(valid(BACKUP) && active_matches(BACKUP));
    if (write_error == 1 || write_error == 2)
        return write_error == 2;
    journal.data[slot][index] = word;
    checkpoint();
    return 1;
}

int floor_store_lock(unsigned slot)
{
    assert(slot > 0 && slot < BLOCKS && journal.lock[slot] == 0xff);
    if (write_error == 3 || write_error == 4)
        return write_error == 4;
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
