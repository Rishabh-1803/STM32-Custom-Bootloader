# ESP32-S3 RAM fixture

This optional controller uses GPIO4 and UART0 at 115200 baud. It supports the same ID and cycle commands as the Arduino fixture. Loading into RAM temporarily interrupts the existing application. Disconnect the relay before resetting or returning to that application.

From this directory in an activated ESP-IDF 5.5.4 environment run `idf.py set-target esp32s3` and `idf.py build`. Check that sdkconfig contains CONFIG_APP_BUILD_TYPE_RAM=y. Use the USB-to-UART socket. With esptool 4.14 and the correct port, run `esptool.py --chip esp32s3 --port COM7 --no-stub load_ram build/relay_ram.bin`. Keep DTR and RTS inactive when opening a terminal or the board may reset. Use line feed without carriage return.

| Request | Expected response |
| --- | --- |
| ID? | F411-RELAY-1 |
| CYCLE 2000 | CUT REQUESTED, then SEQUENCE ENDED after a nominal 2 s assertion and 10 s wait |
| METER 15000 | METER START, then METER END after a nominal 15 s assertion and 0.5 s settling delay |

For METER, leave the target disconnected and all three switch contacts isolated from external circuits. Use the external NPN driver described in the [bench procedure](../../docs/bench-checkpoint.md). Check each pair before, during and after assertion. The resting closed pair must open and one other pair must close. Their shared terminal is common. Stop if the original state fails to return.

The initial unloaded cycle completed in 12.00 seconds on the host. That observation covers the serial handshake and sequence only. The meter extension and physical switching still require bench verification. See [issue #6](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/issues/6).
