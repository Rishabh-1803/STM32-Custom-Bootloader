/* Host-only flash model. Run as a subprocess with current and retired signers. */
#define _GNU_SOURCE
#ifdef NDEBUG
#error This test harness requires assertions
#endif
#include <assert.h>
#include <setjmp.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#ifdef _WIN32
#include <windows.h>
#else
#include <sys/mman.h>
#endif

#define FLASH_SECTOR_4 4
#define FLASH_SECTOR_6 6
#define FLASH_TYPEERASE_SECTORS 0
#define FLASH_TYPEPROGRAM_WORD 2
#define FLASH_VOLTAGE_RANGE_3 3
#define HAL_OK 0
typedef struct { unsigned TypeErase, Sector, NbSectors, VoltageRange; } FLASH_EraseInitTypeDef;
static struct { unsigned KR, PR, RLR, SR; } watchdog;
#define IWDG (&watchdog)
static int unlocked;
static int HAL_FLASH_Unlock(void) { unlocked = 1; return HAL_OK; }
static void HAL_FLASH_Lock(void) { unlocked = 0; }
static int HAL_FLASH_Program(unsigned, uint32_t, uint32_t);
static int HAL_FLASHEx_Erase(FLASH_EraseInitTypeDef *, uint32_t *);

#include "authenticated_boot.c"

static jmp_buf reset;
static unsigned operations, stop_after;
static void checkpoint(void)
{
    if (++operations == stop_after)
        longjmp(reset, 1);
}

#ifdef F411_VERSION_FLOOR
#include "host_floor.h"
#endif

static int HAL_FLASHEx_Erase(FLASH_EraseInitTypeDef *erase, uint32_t *error)
{
    (void)error;
    assert(unlocked && erase->NbSectors == 1);
    assert(erase->Sector == FLASH_SECTOR_4 || erase->Sector == FLASH_SECTOR_6);
    if (erase->Sector == FLASH_SECTOR_4)
        memset((void *)ACTIVE, 0xff, 65536);
    else
        memset((void *)BACKUP, 0xff, 131072);
    checkpoint();
    return HAL_OK;
}

static int HAL_FLASH_Program(unsigned type, uint32_t address, uint32_t value)
{
    assert(unlocked && type == FLASH_TYPEPROGRAM_WORD && address % 4 == 0);
    assert((address >= ACTIVE && address < ACTIVE + 65536) ||
           (address >= BACKUP && address < CANDIDATE) || address == TRIAL_FLAG);
    uint32_t *word = (uint32_t *)(uintptr_t)address;
    assert((*word & value) == value);
    *word = value;
    checkpoint();
    return HAL_OK;
}

enum { PAYLOAD = 13, RECORD = 16 + 80 + PAYLOAD };
static uint8_t old_record[RECORD], new_record[RECORD];
enum phase { TRIAL, RESTORE, PROMOTE };

static void prepare(enum phase phase)
{
#ifdef F411_VERSION_FLOOR
    provision();
#endif
    memset((void *)ACTIVE, 0xff, 0x70000);
    memcpy((void *)BACKUP, old_record, RECORD);
    memcpy((void *)CANDIDATE, new_record, RECORD);
    memcpy((void *)ACTIVE, (phase == TRIAL ? old_record : new_record) + 32, PAYLOAD);
    if (phase != TRIAL)
        *(uint32_t *)TRIAL_FLAG = TRIED;
    if (phase == PROMOTE)
        *(uint32_t *)HEALTH_FLAG = HEALTHY;
}

static int boot(unsigned cut)
{
    operations = 0;
    stop_after = cut;
    unlocked = 0;
    memset(&watchdog, 0, sizeof watchdog);
    if (setjmp(reset))
        return -1;
    int ready = authenticated_boot_ready();
    assert(!unlocked);
    return ready;
}

static void sweep(enum phase phase)
{
    prepare(phase);
    assert(boot(0) == 1);
    unsigned count = operations;
#ifdef F411_VERSION_FLOOR
    assert(current_floor() == (phase == PROMOTE ? 2U : 1U));
    unsigned extra = phase == PROMOTE ? WORDS + 1 : 0;
#else
    unsigned extra = 0;
#endif
    assert(count == extra + (phase == PROMOTE ? 1 + (RECORD + 3)/4 :
                     1 + (PAYLOAD + 3)/4 + (phase == TRIAL)));
    assert((watchdog.KR == 0xAAAA) == (phase == TRIAL));
    assert(active_matches(phase == RESTORE ? BACKUP : CANDIDATE));
    const uint8_t *expected = phase == PROMOTE ? new_record : old_record;
    for (unsigned cut = 1; cut <= count; ++cut) {
        prepare(phase);
        assert(boot(cut) == -1);
        assert(WORD(TRIAL_FLAG) == TRIED);
        assert(!memcmp((void *)CANDIDATE, new_record, RECORD));
        if (phase == PROMOTE && cut < count) {
            assert(!candidate_can_be_replaced(new_record + 16));
            assert(!candidate_can_be_replaced(old_record + 16));
        }
        assert(boot(0) == 1 && watchdog.KR == 0);
        assert(!memcmp((void *)ACTIVE, expected + 32, PAYLOAD));
        assert(!memcmp((void *)BACKUP, expected, RECORD));
        assert(boot(0) == 1 && operations == 0);
#ifdef F411_VERSION_FLOOR
        assert(current_floor() == (phase == PROMOTE ? 2U : 1U));
#endif
    }
    printf("%u checkpoints passed\n", count);
}

int main(int argc, char **argv)
{
    assert(argc == 2);
    FILE *file = fopen(argv[1], "rb");
    assert(file && fread(old_record, RECORD, 1, file) == 1);
    assert(fread(new_record, RECORD, 1, file) == 1);
    uint8_t retired[RECORD];
    assert(fread(retired, RECORD, 1, file) == 1 && fgetc(file) == EOF);
    fclose(file);
    /* Never replace an existing mapping in the host process. */
#ifdef _WIN32
    void *flash = VirtualAlloc((void *)ACTIVE, 0x70000, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE);
#else
    void *flash = mmap((void *)ACTIVE, 0x70000, PROT_READ | PROT_WRITE,
                       MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
#endif
    assert(flash == (void *)ACTIVE);
    /* The retired signer has a higher version and both health markers.
     * Its record must neither displace a valid baseline nor boot by itself. */
    prepare(PROMOTE);
    memcpy((void *)CANDIDATE, retired, RECORD);
    assert(!valid(CANDIDATE));
    assert(boot(0) == 1 && active_matches(BACKUP) && !watchdog.KR);
    assert(!memcmp((void *)BACKUP, old_record, RECORD));
    memcpy((void *)BACKUP, retired, RECORD);
    memcpy((void *)ACTIVE, retired + 32, PAYLOAD);
    assert(boot(0) == 0 && !operations);
    puts("Retired signer rejected in candidate and backup");
#ifdef F411_VERSION_FLOOR
    prepare(PROMOTE);
    assert(candidate_can_be_replaced(new_record + 16));
    assert(!candidate_can_be_replaced(old_record + 16));
    assert(boot(0) && current_floor() == 2);
    assert(!candidate_can_be_replaced(old_record + 16));
    assert(!candidate_can_be_replaced(new_record + 16));
    /* Check every single-bit fault in the committed record and every partial lock.
     * Do not leave a corrupted record in place for the next case. */
    for (unsigned i = 0; i < WORDS; ++i) {
        for (uint32_t bit = 1; bit; bit <<= 1) {
            journal.data[1][i] ^= bit;
            assert(!boot(0) && !operations && !candidate_can_be_replaced(new_record + 16));
            journal.data[1][i] ^= bit;
        }
    }
    for (unsigned lock = 1; lock < 0xff; ++lock) {
        journal.lock[1] = (uint8_t)lock;
        assert(!boot(0) && !operations && !candidate_can_be_replaced(new_record + 16));
    }
    journal.lock[1] = 0;
    assert(current_floor() == 2);
    puts("256 record bit faults and 254 partial locks rejected");
    prepare(TRIAL);
    for (unsigned i = 1; i < BLOCKS; ++i)
        journal.data[i][0] = 0; /* consumed by interrupted writes */
    assert(boot(0) && !operations && !watchdog.KR && active_matches(BACKUP));
    assert(current_floor() == 1 && WORD(TRIAL_FLAG) == UINT32_MAX);
    /* With one slot remaining, a cut before lock can exhaust the journal.
     * Refuse execution until service restores the floor-version record. */
    prepare(PROMOTE);
    for (unsigned i = 1; i < BLOCKS-1; ++i)
        journal.data[i][0] = 0;
    assert(boot(1 + (RECORD+3)/4 + WORDS) == -1);
    assert(!boot(0) && !operations && current_floor() == 1);
    assert(!candidate_can_be_replaced(new_record + 16));
    assert(candidate_can_be_replaced(old_record + 16));
    memcpy((void *)CANDIDATE, old_record, RECORD);
    assert(boot(0) && current_floor() == 1 && active_matches(BACKUP));
    prepare(PROMOTE);
    read_error = 1;
    assert(!boot(0) && !operations && !candidate_can_be_replaced(new_record + 16));
    read_error = 0;
    memset(&journal, 0xff, sizeof journal);
    assert(!boot(0) && !operations && !candidate_can_be_replaced(new_record + 16));
    for (write_error = 1; write_error <= 4; ++write_error) {
        prepare(PROMOTE);
        assert(!boot(0) && current_floor() == 1 && !candidate_can_be_replaced(new_record + 16));
        assert(journal.lock[1] == 0xff);
        int fault = write_error;
        write_error = 0;
        assert(boot(0) && current_floor() == 2 && operations == WORDS+1);
        /* Failed locks consume slot 1. The retry must use a fresh slot. */
        assert(journal.lock[fault >= 3 ? 2 : 1] == 0);
        write_error = fault;
    }
    write_error = 0;
    /* Simulate restoring both writable records and active to v1. */
    memcpy((void *)BACKUP, old_record, RECORD);
    memcpy((void *)CANDIDATE, old_record, RECORD);
    memcpy((void *)ACTIVE, old_record + 32, PAYLOAD);
    assert(!boot(0) && !operations && current_floor() == 2);
    memset((void *)BACKUP, 0xff, RECORD);
    assert(!boot(0) && !operations);
    assert(!candidate_can_be_replaced(old_record + 16));
    assert(candidate_can_be_replaced(new_record + 16));
    memcpy((void *)CANDIDATE, new_record, RECORD);
    memset((void *)TRIAL_FLAG, 0xff, 8);
    assert(!candidate_can_be_replaced(new_record + 16));
    assert(boot(0) && current_floor() == 2 && active_matches(BACKUP));
    assert(WORD(BACKUP+24) == 2);
    prepare(TRIAL);
    memset((void *)BACKUP, 0xff, RECORD);
    memcpy((void *)ACTIVE, new_record + 32, PAYLOAD);
    assert(!boot(0) && current_floor() == 1 && !operations);
#endif
    sweep(TRIAL);
    sweep(RESTORE);
    sweep(PROMOTE);
    /* Model one missing programmed bit at a time in each flash marker. */
    for (uint32_t bit = 1; bit; bit <<= 1) {
        if (!(HEALTHY & bit)) {
            prepare(PROMOTE);
            *(uint32_t *)HEALTH_FLAG |= bit;
            assert(boot(0) == 1 && watchdog.KR == 0);
            assert(!memcmp((void *)ACTIVE, old_record + 32, PAYLOAD));
            assert(!memcmp((void *)BACKUP, old_record, RECORD));
        }
        if (!(TRIED & bit)) {
            prepare(TRIAL);
            *(uint32_t *)TRIAL_FLAG = TRIED | bit;
            assert(boot(0) == 1 && operations == 0 && watchdog.KR == 0);
        }
    }
    prepare(TRIAL);
    ((uint8_t *)CANDIDATE)[RECORD-1] ^= 1;
    assert(boot(0) == 1 && operations == 0 && active_matches(BACKUP));
    ((uint8_t *)BACKUP)[RECORD-1] ^= 1;
    assert(boot(0) == 0 && operations == 0);
    return 0;
}
