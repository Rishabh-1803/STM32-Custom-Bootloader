#ifndef SIGNED_IMAGE_H
#define SIGNED_IMAGE_H
#include <stdint.h>
#include <stddef.h>
int signed_image_valid(const uint8_t *data, size_t length, const uint8_t key[32]);
#endif
