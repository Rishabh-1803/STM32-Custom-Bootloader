#ifndef YMODEM_RECEIVER_H
#define YMODEM_RECEIVER_H

#include <stddef.h>
#include <stdint.h>

#define YMODEM_REPLY_MAX 32

/* The USB interrupt and foreground UART share one staging buffer.
 * Serialize UART dispatch against the USB interrupt. */
size_t ymodem_uart_feed(uint8_t byte, uint8_t *reply, uint32_t now);
size_t ymodem_usb_feed(uint8_t byte, uint8_t *reply, uint32_t now);
void ymodem_usb_reset(void);
int ymodem_uart_active(void);
/* While a save is pending, new sessions are refused until the foreground releases it. */
const uint8_t *ymodem_pending_save(uint32_t *length, uint32_t *crc32);
void ymodem_save_finished(void);
void ymodem_reset(void);
size_t ymodem_feed(uint8_t byte, uint8_t *reply);
#endif
