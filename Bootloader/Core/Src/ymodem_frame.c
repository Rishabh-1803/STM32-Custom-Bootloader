#include "ymodem_frame.h"

bool ymodem_frame_valid(const uint8_t *frame, size_t length)
{
    if (frame == NULL || length < 5)
        return false;

    size_t payload_length;
    switch (frame[0]) {
    case 0x01: payload_length = 128; break;
    case 0x02: payload_length = 1024; break;
    default: return false;
    }

    if (length != payload_length + 5 || (frame[1] ^ frame[2]) != 0xff)
        return false;

    uint16_t crc = 0;
    for (size_t offset = 3; offset < length - 2; ++offset) {
        crc ^= (uint16_t)frame[offset] << 8;
        for (unsigned bit = 0; bit < 8; ++bit) {
            if (crc & 0x8000)
                crc = (uint16_t)((crc << 1) ^ 0x1021);
            else
                crc = (uint16_t)(crc << 1);
        }
    }
    return frame[length - 2] == (crc >> 8) && frame[length - 1] == (crc & 0xff);
}
