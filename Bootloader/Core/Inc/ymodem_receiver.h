#ifndef YMODEM_RECEIVER_H
#define YMODEM_RECEIVER_H

#include <stddef.h>
#include <stdint.h>

#define YMODEM_REPLY_MAX 32

/* A single receiver is owned by the USB service. Replies fit in YMODEM_REPLY_MAX.
 * A U command opens a new diagnostic transfer. The image is staged in RAM until reset or the next transfer. */
/* While a save is pending, new sessions are refused until the foreground releases it. */
const uint8_t *ymodem_pending_save(uint32_t *length, uint32_t *crc32);
void ymodem_save_finished(void);
void ymodem_reset(void);
size_t ymodem_feed(uint8_t byte, uint8_t *reply);
#endif
