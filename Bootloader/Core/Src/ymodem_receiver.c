#include "ymodem_receiver.h"
#include "ymodem_frame.h"
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

enum phase { IDLE, HEADER, DATA, END_BATCH, COMPLETE };
enum { ACK = 6, NAK = 21, CAN = 24, IMAGE_LIMIT = 16 * 1024 };

static enum phase phase;
static volatile bool save_pending;
static uint32_t save_length, save_crc;

void ymodem_save_finished(void)
{
    ymodem_reset();
    save_pending = false;
}
static uint8_t frame[1029], expected;
static size_t used, frame_length;
static uint8_t staging[IMAGE_LIMIT];
static uint32_t size, received, verified_crc;
static volatile bool uart_active;
static uint32_t last_activity;
static size_t prefix_length;

const uint8_t *ymodem_pending_save(uint32_t *length, uint32_t *crc32)
{
    if (!save_pending)
        return NULL;
    *length = save_length;
    *crc32 = save_crc;
    return staging;
}

void ymodem_reset(void)
{
    uart_active = false;
    prefix_length = 0;
    phase = IDLE;
    used = 0;
    received = 0;
    size = 0;
}

int ymodem_uart_active(void)
{
    return uart_active;
}

void ymodem_usb_reset(void)
{
    if (!uart_active && !save_pending)
        ymodem_reset();
}

static void expire_session(uint32_t now)
{
    if (!save_pending && (uint32_t)(now - last_activity) > 15000U)
        ymodem_reset();
}

size_t ymodem_usb_feed(uint8_t byte, uint8_t *reply, uint32_t now)
{
    expire_session(now);
    if (uart_active || save_pending)
        return 0;
    prefix_length = 0;
    last_activity = now;
    return ymodem_feed(byte, reply);
}

size_t ymodem_uart_feed(uint8_t byte, uint8_t *reply, uint32_t now)
{
    static const uint8_t prefix[] = "F411-YMODEM\r";
    expire_session(now);
    if (save_pending)
        return 0;
    if (uart_active)
    {
        last_activity = now;
        size_t length = ymodem_feed(byte, reply);
        uart_active = phase != IDLE || save_pending;
        return length;
    }

    /* Echo each prefix byte except the last, which requests YMODEM-CRC. */
    if (phase == IDLE)
    {
        last_activity = now;
        if (byte == prefix[prefix_length])
            ++prefix_length;
        else
            prefix_length = byte == prefix[0] ? 1U : 0U;
        if (prefix_length == sizeof(prefix) - 1U)
        {
            size_t length = ymodem_feed('U', reply);
            uart_active = true;
            return length;
        }
    }
    reply[0] = byte;
    return 1;
}

static bool read_size(const uint8_t *data, size_t length)
{
    const uint8_t *end = data + length;
    const uint8_t *p = memchr(data, 0, length);
    if (!p || p == data || ++p == end || *p < '0' || *p > '9')
        return false;
    size = 0;
    while (p < end && *p >= '0' && *p <= '9') {
        size = size * 10 + (*p++ - '0');
        if (size > IMAGE_LIMIT)
            return false;
    }
    return size && p < end && (*p == 0 || *p == ' ');
}

static uint32_t staged_crc32(void)
{
    uint32_t crc = UINT32_MAX;
    for (size_t i = 0; i < received; ++i) {
        crc ^= staging[i];
        for (unsigned bit = 0; bit < 8; ++bit)
            crc = (crc >> 1) ^ ((crc & 1U) ? 0xedb88320U : 0U);
    }
    return ~crc;
}

static size_t process_frame(uint8_t *reply)
{
    reply[0] = NAK;
    if (!ymodem_frame_valid(frame, frame_length))
        return 1;
    uint8_t number = frame[1];
    const uint8_t *data = frame + 3;
    size_t count = frame_length - 5;
    if (phase == HEADER && number == 0) {
        if (!read_size(data, count)) {
            ymodem_reset();
            reply[0] = CAN;
            return 1;
        }
        expected = 1;
        phase = DATA;
        reply[0] = ACK;
        reply[1] = 'C';
        return 2;
    }
    if ((phase == END_BATCH || phase == COMPLETE) && !number && !data[0]) {
        if (phase == END_BATCH)
            verified_crc = staged_crc32();
        phase = COMPLETE;
        reply[0] = ACK;
        return 1 + (size_t)snprintf((char *)reply + 1, YMODEM_REPLY_MAX - 1,
                                    "CRC32 %08lX %lu\n", (unsigned long)verified_crc,
                                    (unsigned long)received);
    }
    if (phase != DATA)
        return 1;
    if (number == (uint8_t)(expected - 1)) {
        reply[0] = ACK;
        if (!received) {
            reply[1] = 'C';
            return 2;
        }
        return 1;
    }
    if (number != expected || received == size)
        return 1;
    if (count > size - received)
        count = size - received;
    memcpy(staging + received, data, count);
    received += count;
    ++expected;
    reply[0] = ACK;
    return 1;
}

size_t ymodem_feed(uint8_t byte, uint8_t *reply)
{
    if (save_pending)
        return 0;
    if (!used) {
        if (phase == COMPLETE && byte == 'P') {
            save_length = received;
            save_crc = verified_crc;
            phase = IDLE;
            save_pending = true;
            return 0;
        }
        if ((phase == IDLE || phase == COMPLETE) && byte == 'U') {
            ymodem_reset();
            phase = HEADER;
            reply[0] = 'C';
            return 1;
        }
        if (phase == IDLE)
            return 0;
        if (byte == CAN) {
            ymodem_reset();
            return 0;
        }
        if (byte == 4) {
            if ((phase == DATA || phase == END_BATCH) && received == size) {
                phase = END_BATCH;
                reply[0] = ACK;
                reply[1] = 'C';
                return 2;
            }
            reply[0] = NAK;
            return 1;
        }
        if (byte != 1 && byte != 2)
            return 0;
        frame_length = byte == 1 ? 133 : 1029;
    }
    frame[used++] = byte;
    if (used < frame_length)
        return 0;
    used = 0;
    return process_frame(reply);
}
