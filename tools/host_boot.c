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
    assert(count == (phase == PROMOTE ? 1 + (RECORD + 3)/4 :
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
