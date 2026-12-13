#include <string.h>
#include <stdbool.h>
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
