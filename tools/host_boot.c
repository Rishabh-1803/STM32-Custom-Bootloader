/* Host-only flash model. Run as a subprocess with two signed test records. */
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
static uint32_t counter;
static int read_error, write_error;
int floor_read(uint32_t *value)
{
    *value = counter;
    return !read_error;
}
int floor_advance(uint32_t expected, uint32_t next)
{
    assert(expected == counter && next > counter);
    assert(WORD(TRIAL_FLAG) == TRIED && WORD(HEALTH_FLAG) == HEALTHY);
    assert(valid(BACKUP) && active_matches(BACKUP));
    if (write_error)
        return write_error == 2; /* Simulate false success. */
    counter = next;
    checkpoint();
    return 1;
}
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
    counter = 1;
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
    assert(counter == (phase == PROMOTE ? 2U : 1U));
    unsigned extra = phase == PROMOTE;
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
        if (phase == PROMOTE && cut < count)
            assert(!candidate_can_be_replaced());
        assert(boot(0) == 1 && watchdog.KR == 0);
        assert(!memcmp((void *)ACTIVE, expected + 32, PAYLOAD));
        assert(!memcmp((void *)BACKUP, expected, RECORD));
        assert(boot(0) == 1 && operations == 0);
#ifdef F411_VERSION_FLOOR
        assert(counter == (phase == PROMOTE ? 2U : 1U));
#endif
    }
    printf("%u checkpoints passed\n", count);
}

int main(int argc, char **argv)
{
    assert(argc == 2);
    FILE *file = fopen(argv[1], "rb");
    assert(file && fread(old_record, RECORD, 1, file) == 1);
    assert(fread(new_record, RECORD, 1, file) == 1 && fgetc(file) == EOF);
    fclose(file);
    /* Never replace an existing mapping in the host process. */
#ifdef _WIN32
    void *flash = VirtualAlloc((void *)ACTIVE, 0x70000, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE);
#else
    void *flash = mmap((void *)ACTIVE, 0x70000, PROT_READ | PROT_WRITE,
                       MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
#endif
    assert(flash == (void *)ACTIVE);
#ifdef F411_VERSION_FLOOR
    prepare(PROMOTE);
    read_error = 1;
    assert(!boot(0) && !operations && !candidate_can_be_replaced());
    read_error = 0;
    counter = 0;
    assert(!boot(0) && !operations && !candidate_can_be_replaced());
    for (write_error = 1; write_error <= 2; ++write_error) {
        prepare(PROMOTE);
        assert(!boot(0) && counter == 1 && !candidate_can_be_replaced());
    }
    write_error = 0;
    assert(boot(0) && counter == 2 && operations == 1);
    /* Simulate restoring both writable records and active to v1. */
    memcpy((void *)BACKUP, old_record, RECORD);
    memcpy((void *)CANDIDATE, old_record, RECORD);
    memcpy((void *)ACTIVE, old_record + 32, PAYLOAD);
    assert(!boot(0) && !operations && counter == 2);
    memset((void *)BACKUP, 0xff, RECORD);
    assert(!boot(0) && !operations);
    memcpy((void *)CANDIDATE, new_record, RECORD);
    memset((void *)TRIAL_FLAG, 0xff, 8);
    assert(!candidate_can_be_replaced());
    assert(boot(0) && counter == 2 && active_matches(BACKUP));
    assert(WORD(BACKUP+24) == 2);
    prepare(TRIAL);
    memset((void *)BACKUP, 0xff, RECORD);
    memcpy((void *)ACTIVE, new_record + 32, PAYLOAD);
    assert(!boot(0) && counter == 1 && !operations);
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
