#include <string.h>
#include <stdbool.h>
#include <stdint.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "driver/gpio.h"
#include "driver/uart.h"
#include "esp_err.h"

#define DRIVE GPIO_NUM_4
#define PORT UART_NUM_0

static void reply(const char *s) {
    uart_write_bytes(PORT, s, strlen(s));
}

/* A frame holds 20 ms samples. Bit 1 is the target rail, bit 0 is PC13.
 * Never wait for the host while the relay is energized. */
#define RAIL GPIO_NUM_5
#define BLINK GPIO_NUM_6
#define STEP pdMS_TO_TICKS(20)
static char samples[600];

static bool capture(unsigned count, bool cycle) {
    TickType_t start = xTaskGetTickCount(), wake = start;
    bool timely = true;
    for (unsigned i = 0; i < count; ++i) {
        if (cycle && i == 100)
            ESP_ERROR_CHECK(gpio_set_level(DRIVE, 0));
        if ((TickType_t)(xTaskGetTickCount() - start) != i * STEP)
            timely = false;
        samples[i] = '0' + 2 * gpio_get_level(RAIL) + gpio_get_level(BLINK);
        vTaskDelayUntil(&wake, STEP);
    }
    return timely;
}

static void observe(bool cycle) {
    const gpio_config_t inputs = {
        .pin_bit_mask = (1ULL << RAIL) | (1ULL << BLINK),
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    ESP_ERROR_CHECK(gpio_config(&inputs));
    unsigned count = cycle ? 600 : 200;
    if (cycle && !gpio_get_level(RAIL)) {
        reply("RAIL LOW\n");
        return;
    }
    if (cycle)
        ESP_ERROR_CHECK(gpio_set_level(DRIVE, 1));
    bool ok = capture(count, cycle);
    ESP_ERROR_CHECK(gpio_set_level(DRIVE, 0));
    ESP_ERROR_CHECK(uart_flush_input(PORT));
    if (!ok) {
        reply("TIMING ERROR\n");
        return;
    }
    uint16_t crc = 0;
    for (unsigned i = 0; i < count; ++i) {
        crc ^= (uint16_t)samples[i] << 8;
        for (unsigned j = 0; j < 8; ++j)
            crc = (crc << 1) ^ ((crc & 0x8000) ? 0x1021 : 0);
    }
    const char hex[] = "0123456789ABCDEF";
    char suffix[] = " 0000\n";
    for (unsigned i = 0; i < 4; ++i)
        suffix[i + 1] = hex[(crc >> (12 - i * 4)) & 15];
    reply(cycle ? "TRACE " : "BASE ");
    uart_write_bytes(PORT, samples, count);
    reply(suffix);
}

void app_main(void) {
    ESP_ERROR_CHECK(gpio_reset_pin(DRIVE));
    ESP_ERROR_CHECK(gpio_set_level(DRIVE, 0));
    ESP_ERROR_CHECK(gpio_set_direction(DRIVE, GPIO_MODE_OUTPUT));
    ESP_ERROR_CHECK(uart_driver_install(PORT, 512, 0, 0, NULL, 0));
    char line[24];
    unsigned used = 0;
    bool bad = false;
    for (;;) {
        unsigned char c;
        if (uart_read_bytes(PORT, &c, 1, portMAX_DELAY) != 1) continue;
        if (c != '\n') {
            if (c < 32 || c > 126 || used >= sizeof(line)-1) bad = true;
            else line[used++] = c;
            continue;
        }
        line[used] = 0;
        if (!bad && !strcmp(line, "ID?")) {
            reply("F411-RELAY-1\n");
        } else if (!bad && !strcmp(line, "BASE?")) {
            observe(false);
        } else if (!bad && !strcmp(line, "TRACE 2000")) {
            observe(true);
        } else if (!bad && (!strcmp(line, "CYCLE 2000") || !strcmp(line, "METER 15000"))) {
            bool meter = line[0] == 'M';
            reply(meter ? "METER START\n" : "CUT REQUESTED\n");
            ESP_ERROR_CHECK(gpio_set_level(DRIVE, 1));
            vTaskDelay(pdMS_TO_TICKS(meter ? 15000 : 2000));
            ESP_ERROR_CHECK(gpio_set_level(DRIVE, 0));
            vTaskDelay(pdMS_TO_TICKS(meter ? 500 : 10000));
            ESP_ERROR_CHECK(uart_flush_input(PORT));
            reply(meter ? "METER END\n" : "SEQUENCE ENDED\n");
        } else reply("INVALID\n");
        bad = false;
        used = 0;
    }
}
