# ESP32-S3 RAM fixture

This optional controller uses GPIO4 and UART0 at 115200 baud. It supports the same ID and cycle commands as the Arduino fixture. Loading into RAM temporarily interrupts the existing application. Disconnect the relay before resetting or returning to that application.

From this directory in an activated ESP-IDF 5.5.4 environment run `idf.py set-target esp32s3` and `idf.py build`. Check that sdkconfig contains CONFIG_APP_BUILD_TYPE_RAM=y. Use the USB-to-UART socket. With esptool 4.14 and the correct port, run `esptool.py --chip esp32s3 --port COM7 --no-stub load_ram build/relay_ram.bin`. Keep DTR and RTS inactive when opening a terminal or the board may reset. Use line feed without carriage return.

| Request | Expected response |
| --- | --- |
| ID? | F411-RELAY-1 |
| CYCLE 2000 | CUT REQUESTED, then SEQUENCE ENDED after a nominal 2 s assertion and 10 s wait |
| METER 15000 | METER START, then METER END after a nominal 15 s assertion and 0.5 s settling delay |

For the isolated continuity check with METER, leave the target disconnected and all three switch contacts isolated from external circuits. Use the external NPN driver described in the [bench procedure](../../docs/bench-checkpoint.md). Check each pair before, during and after assertion. The resting closed pair must open and one other pair must close. Their shared terminal is common. Stop if the original state fails to return.

The initial unloaded cycle completed in 12.00 seconds on the host. That observation covers the serial handshake and sequence only. The later [v10 run](../../docs/relay-v10.md) verified the contacts, switched supply and observed recovery. See [issue #6](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/issues/6).

## Observed cold cycles

The ESP-IDF RAM build ran on a physical fixture. TRACE records the supply indication and heartbeat at 20 ms intervals. The simple CYCLE request only acknowledges commands.

The input channels are GPIO5 for a conditioned 3.3 V power indication and GPIO6 for the PC13 blink signal. They are digital inputs with internal pulls disabled during observation. Validate each channel independently, including its unpowered state and the startup state of the resident ESP firmware. Prevent backfeeding. Never apply 5 V to a GPIO. Only use an isolated low-voltage bench setup with one switched target supply. Leave sensing disconnected during contact tests.

After separately validating the fixture, use the exact signed application reference. From the repository root run the following with an already running RAM controller. A port reset loses the RAM controller and requires a reload.

```powershell
python tools/observe_cycles.py v10.signed --port COM7 --armed --count 1
python tools/observe_cycles.py v10.signed --replay path/to/events.jsonl
```

Each cycle starts with ID and BASE? (four seconds, 200 samples). An unstable rail or missing heartbeat stops the run before any cut. TRACE 2000 captures 600 samples across a nominal two-second cut and ten-second recovery. The controller releases the relay independently of the host. Bit 1 represents power and bit 0 represents PC13 in each ASCII digit. A CRC16-XMODEM covers the digits. Timing errors, missing data and failed checks stop further commands.

The host requires a continuously low rail from 0.5 s through the last sample before release, a continuously high rail from 0.5 s after release and at least five blink transitions in the last seven seconds with 0.8 to 1.2 s spacing. These are bench acceptance windows. A digital low does not measure residual voltage. The LED pattern cannot identify firmware or prove an erase was interrupted.

The JSONL file records the reference hash, UTC times, raw traces and derived edges. Replay recomputes acceptance and checks completeness. Logs are unsigned. Independently verify the target with SWD before and after the sequence. For the tested negative control, start with a working blink and hold PA0 KEY through the next power cycle. The loader stays in update mode. Expect a healthy rail, missing blink and an abort before the second cut. Release KEY and reset once to restore the blink. Never rewire under power.

## Final readback report

Use an ST-Link-only connection and the exact signed reference for each readback. Keep the capture directories separate. Power down and isolate the fixture before changing supply paths. Between captures, run the observed cycle command above with the validated fixture. A change to ST-Link power introduces a fresh boot.

```powershell
python tools/check_promotion.py v10.signed --output .build/before
# After the observed run and restoring the ST-Link-only setup
python tools/check_promotion.py v10.signed --output .build/after
```

Use the two timestamped directories printed by the readback commands, along with the log printed by observe_cycles.py. The following command works offline.

```powershell
python tools/audit_cycles.py v10.signed path/to/events.jsonl path/to/before-capture path/to/after-capture report.json
```

The report records the expected package digest, log digest, selected flash-region digests and per-cycle observations. It rejects failure logs, mismatched references and the same file reused for both captures. Keep the originals for review. File comparisons cannot detect an operator deliberately copying a capture or establish the chronological order of acquisition.
