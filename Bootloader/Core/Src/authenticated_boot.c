/* Authenticated boot and interrupted-copy recovery for the 16 KiB package profile. */
#include "main.h"
#include "signed_image.h"
#include "bench_public_key.h"
#include <string.h>

#ifdef F411_VERSION_FLOOR
/* No default hardware backend. All calls must fail closed on storage errors. */
extern int floor_read(uint32_t *value);
extern int floor_has_capacity(uint32_t expected);
extern int floor_advance(uint32_t expected, uint32_t next);

static int commit_floor(uint32_t previous, uint32_t next)
{
    uint32_t actual;
    return floor_advance(previous, next) && floor_read(&actual) && actual == next;
}
#endif

#define ACTIVE 0x08010000U
#define BACKUP 0x08040000U
#define CANDIDATE 0x08060000U
#define STG1 0x31475453U
#define TRIED 0x54524931U
#define HEALTHY 0x4f4b4131U
#define MAX_PACKAGE 16384U
#define WORD(a) (*(const volatile uint32_t *)(a))
#define TRIAL_FLAG (CANDIDATE + 0x5000U)
#define HEALTH_FLAG (TRIAL_FLAG + 4U)

static int valid(uint32_t base)
{
    uint32_t n = WORD(base + 4U);
    if (WORD(base) != STG1 || n < 88 || n > MAX_PACKAGE)
        return 0;
    const uint8_t *package = (const uint8_t *)(base + 16U);
    if (!signed_image_valid(package, n, bench_public_key))
        return 0;
    uint32_t sp = WORD(base + 32U), pc = WORD(base + 36U);
    return sp > 0x20000000U && sp <= 0x20020000U && !(sp & 7U) &&
           (pc & 1U) && (pc & ~1U) >= ACTIVE && (pc & ~1U) < ACTIVE + n - 80U;
}

static int program(uint32_t address, uint32_t value)
{
    return HAL_FLASH_Program(FLASH_TYPEPROGRAM_WORD, address, value) == HAL_OK &&
           WORD(address) == value;
}

static int copy_sector(uint32_t sector, uint32_t dst, uint32_t src, uint32_t n, int record)
{
    FLASH_EraseInitTypeDef erase = {0};
    erase.TypeErase = FLASH_TYPEERASE_SECTORS;
    erase.Sector = sector;
    erase.NbSectors = 1;
    erase.VoltageRange = FLASH_VOLTAGE_RANGE_3;
    uint32_t error;
    if (HAL_FLASHEx_Erase(&erase, &error) != HAL_OK)
        return 0;
    for (uint32_t i = record ? 4U : 0U; i < n; i += 4U) {
        uint32_t word = UINT32_MAX;
        memcpy(&word, (const void *)(src+i), n-i < 4 ? n-i : 4);
        if (!program(dst+i, word))
            return 0;
    }
    if (record && !program(dst, STG1))
        return 0;
    return memcmp((const void *)dst, (const void *)src, n) == 0;
}

static int active_matches(uint32_t slot)
{
    return memcmp((const void *)ACTIVE, (const void *)(slot + 32U),
                  WORD(slot + 4U) - 80U) == 0;
}

static int install(uint32_t slot)
{
    return active_matches(slot) ||
           copy_sector(FLASH_SECTOR_4, ACTIVE, slot+32U, WORD(slot+4U)-80U, 0);
}

/* Called on KEY-released boot with flash unlocked. Every executable source
 * is signature checked. Sector 7 stays intact throughout backup promotion. */
static int select_application(void)
{
    int candidate = valid(CANDIDATE);
    int backup = valid(BACKUP);
#ifdef F411_VERSION_FLOOR
    uint32_t floor;
    if (!floor_read(&floor) || !floor)
        return 0;
    /* Protected profiles are provisioned with a known confirmed version.
     * A writable slot alone cannot establish a new trusted baseline. */
    backup = backup && WORD(BACKUP + 24U) == floor;
    candidate = candidate && WORD(CANDIDATE + 24U) >= floor;
#endif
    if (!candidate)
        return backup && install(BACKUP);
    uint32_t version = WORD(CANDIDATE + 24U);
    if (backup && version <= WORD(BACKUP + 24U))
        return install(BACKUP);
#ifdef F411_VERSION_FLOOR
    /* Never start a newer trial or erase an established backup if the
     * protected store has no slot left for a successful confirmation. */
    if (version > floor && !floor_has_capacity(floor))
        return backup && install(BACKUP);
    if (version == floor ||
        (WORD(TRIAL_FLAG) == TRIED && WORD(HEALTH_FLAG) == HEALTHY)) {
        /* After a reset between the copy and the counter commit, reuse the
         * verified record without another sector erase. */
        uint32_t count = WORD(CANDIDATE + 4U) + 16U;
        if (memcmp((const void *)BACKUP, (const void *)CANDIDATE, count) &&
            !copy_sector(FLASH_SECTOR_6, BACKUP, CANDIDATE, count, 1))
            return 0;
        if (!valid(BACKUP) || !install(BACKUP))
            return 0;
        return version == floor || commit_floor(floor, version);
    }
#else
    /* First provisioning adopts only a signed copy of the running baseline. */
    if ((!backup && active_matches(CANDIDATE) && WORD(TRIAL_FLAG)==UINT32_MAX) ||
        (WORD(TRIAL_FLAG)==TRIED && WORD(HEALTH_FLAG)==HEALTHY)) {
        if (!copy_sector(FLASH_SECTOR_6, BACKUP, CANDIDATE,
                         WORD(CANDIDATE+4U)+16U, 1) || !valid(BACKUP))
            return 0;
        return install(BACKUP);
    }
#endif
    if (!backup)
        return 0;
    if (WORD(TRIAL_FLAG) != UINT32_MAX || WORD(HEALTH_FLAG) != UINT32_MAX)
        return install(BACKUP);
    /* Record the attempt before modifying active flash. Any interrupted copy
     * or unconfirmed reset returns to the signed backup. */
    if (!program(TRIAL_FLAG, TRIED) || !install(CANDIDATE))
        return 0;
    /* Arm only after the trial copy is verified. Software-start mode stops
     * the IWDG on system reset, so the confirmed image needs no watchdog API. */
    IWDG->KR = 0xCCCCU;
    IWDG->KR = 0x5555U;
    IWDG->PR = 4U;
    IWDG->RLR = 4095U;
    while (IWDG->SR != 0U) { }
    IWDG->KR = 0xAAAAU;
    return 1;
}

int candidate_can_be_replaced(const uint8_t *verified_image)
{
    /* During interrupted promotion sector 7 may hold the only confirmed copy. */
#ifdef F411_VERSION_FLOOR
    uint32_t floor;
    if (!floor_read(&floor) || !floor)
        return 0;
    uint32_t version;
    memcpy(&version, verified_image + 8, sizeof version); /* little-endian F411 */
    if (version < floor)
        return 0;
    if (valid(BACKUP) && WORD(BACKUP + 24U) == floor)
        return version > floor && floor_has_capacity(floor);
    /* Without the committed backup, accept only its exact recovery version.
     * Never overwrite the only copy or an unfinished, recoverable promotion. */
    if (version != floor)
        return 0;
    if (!valid(CANDIDATE))
        return 1;
    uint32_t saved = WORD(CANDIDATE + 24U);
    if (saved == floor)
        return 0;
    return !(saved > floor && WORD(TRIAL_FLAG) == TRIED &&
             WORD(HEALTH_FLAG) == HEALTHY && floor_has_capacity(floor));
#else
    (void)verified_image;
    return valid(BACKUP) || !(valid(CANDIDATE) && WORD(HEALTH_FLAG) == HEALTHY);
#endif
}

int authenticated_boot_ready(void)
{
    if (HAL_FLASH_Unlock() != HAL_OK)
        return 0;
    int ready = select_application();
    HAL_FLASH_Lock();
    return ready;
}
