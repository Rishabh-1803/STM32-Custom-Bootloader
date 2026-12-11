#ifndef YMODEM_FRAME_H
#define YMODEM_FRAME_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* Validate one complete SOH/STX frame before the receiver uses its payload.
 * The caller tracks the expected block number and handles retransmissions. */
bool ymodem_frame_valid(const uint8_t *frame, size_t length);

#endif
