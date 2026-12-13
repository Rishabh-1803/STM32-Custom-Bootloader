#ifndef AUTHENTICATED_BOOT_H
#define AUTHENTICATED_BOOT_H
#include <stdint.h>
/* Caller must verify the complete signed F411 package first. */
int candidate_can_be_replaced(const uint8_t *verified_image);
int authenticated_boot_ready(void);
#endif
