#ifndef F411_VERSION_FLOOR_H
#define F411_VERSION_FLOOR_H

#include <stdint.h>

#ifdef F411_VERSION_FLOOR
/* All calls return 1 on success, 0 on failure. Only the loader may append. */
int floor_read(uint32_t *value);
int floor_has_capacity(uint32_t expected);
int floor_advance(uint32_t expected, uint32_t next);

enum { FLOOR_BLOCKS = 16, FLOOR_WORDS = 8 };

/* Platform contract. No default storage, provisioning or erase implementation.
 * Read all eight words and the lock byte together. Only a committed record
 * has lock 0. An erased lock is 0xff. Writes must finish before returning. */
int floor_store_read(unsigned slot, uint32_t words[FLOOR_WORDS], uint8_t *lock);
int floor_store_write(unsigned slot, unsigned index, uint32_t word);
int floor_store_lock(unsigned slot);
#endif

#endif
