#ifndef F411_ENVELOPE_H
#define F411_ENVELOPE_H
#include <stdint.h>
/* Output must hold 16384 bytes. Returns the authenticated inner length or zero. */
uint32_t envelope_open(uint8_t *out, const uint8_t *wire, uint32_t length,
                       const uint8_t public_key[32], const uint8_t transport_key[32],
                       uint32_t *crc);
#endif
