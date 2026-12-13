/* Simulated ESP-IDF calls for the fixture parser and trace encoder. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <assert.h>
#define GPIO_NUM_4 4
#define GPIO_NUM_5 5
#define GPIO_NUM_6 6
#define GPIO_MODE_OUTPUT 1
#define GPIO_MODE_INPUT 0
#define GPIO_PULLUP_DISABLE 0
#define GPIO_PULLDOWN_DISABLE 0
#define GPIO_INTR_DISABLE 0
#define UART_NUM_0 0
#define portMAX_DELAY 0xffffffff
#define ESP_ERROR_CHECK(x) assert((x) == 0)
#define pdMS_TO_TICKS(t) ((t)/10)
typedef struct {
    uint64_t pin_bit_mask;
    int mode, pull_up_en, pull_down_en, intr_type;
} gpio_config_t;
typedef uint32_t TickType_t;
static TickType_t tick;
static int driven;
static TickType_t xTaskGetTickCount(void) { return tick; }
static void vTaskDelayUntil(TickType_t *wake, TickType_t delta) { tick = *wake += delta; }
static void vTaskDelay(TickType_t delta) { tick += delta; }
static int gpio_reset_pin(int pin) { return pin != 4; }
static int gpio_set_level(int pin, int level) { driven = level; return pin != 4; }
static int gpio_set_direction(int pin, int mode) { return pin != 4 || mode != 1; }
static int gpio_get_level(int pin) { return !driven && (pin == 5 || (tick / 100) % 2); }
static int gpio_config(const gpio_config_t *cfg) { return cfg->pin_bit_mask != 96 || cfg->mode; }
#define uart_driver_install(...) 0
#define uart_flush_input(port) 0
#define uart_write_bytes(port, data, count) fwrite(data, 1, count, stdout)
static int read_char(unsigned char *out) {
    int c = getchar();
    if (c == EOF) {
        assert(!driven);
        exit(0);
    }
    *out = c;
    return 1;
}
#define uart_read_bytes(port, buf, n, timeout) read_char(buf)
#include "../bench/relay_ram/main/fixture.c"
int main(void) { app_main(); }
