# USART2 firmware transfer

Enter update mode by holding KEY through reset and releasing KEY after reset.
Use a 3.3 V UART bridge at 115200 8N1 with a common ground. The STM32
transmits on PA2 and receives on PA3. Connect the bridge receiver to PA2
and the bridge transmitter to PA3.

From the repository root, substitute the actual port and binary paths.

```powershell
python tools/check_uart_echo.py COM7
python tools/send_firmware.py COM7 App_Blink/Debug/App_Blink.bin --uart
```

The first command checks individual echoed bytes. The second checks a
YMODEM transfer into RAM against the device-reported CRC32 and length.
For the original 10,380-byte reference binary, expect CRC32 9B8AE0B3.

For staging, use a signed package with a higher version than the confirmed
backup and the matching board key. See the [signing guide](bench-and-interview.md).

```powershell
python tools/send_firmware.py COM7 blink-v7.signed --uart --persist
```

After SAVED, reset with KEY released to attempt the trial. Verify promotion
using the signed record readbacks. SAVED only acknowledges staging.

The UART sender waits for each echoed byte of `F411-YMODEM`, then sends
carriage return and waits for C. USB retains its single U start command.
One transport owns the buffer during a session. After the CRC report,
the UART sender sends CAN to release RAM or P to request signed staging.
After an interrupted transfer, allow 16 seconds of silence before retrying.

## Verified STM32F411 run

The CH343 on COM7 echoed the 10,380-byte reference at 115200 8N1. With the
dual-transport Release loader, the receiver reported CRC32 9B8AE0B3 for
the same reference over YMODEM. A second transfer staged the signed v7
Release blink package with CRC32 36B2C2DA. Version 7 uses the same application
bytes as the earlier v5 build, with a new signed version header.

After reset with KEY released, SWD hot-plug readback matched the complete
application and both copies of the signed record. Both signatures verified
against the bench public key. The flags were 0x54524931 and 0x4F4B4131.

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| Release loader | 32940 | a778d6b10fcaed59234c50e23094bfab2683f402554bdc266f4645905217517b |
| Signed v7 package | 6564 | 5aab028bd917983ea4a3ddbe6a48deb27696db4456e4e8621e874426e9b728e4 |
| Active blink payload | 6484 | 52993f321aa4888a7776afd7c2d135bc2094326ab2f0c37fd15edcf83c3893c0 |
| Backup and candidate, each | 6580 | 125020b09fc0ff96a73280d4da41db1e155b731f156774294db9b65776975792 |

## Rejection tests on the confirmed v7 board

With KEY held through reset, the host sent two copies of the signed v7
package over USART2. Each copy had one bit flipped. Both transfers completed
with matching host and device CRCs. The loader answered FAILED to each
request to persist the package.

| Change | Package bytes | Transfer CRC32 |
| --- | ---: | --- |
| Bit 0 of payload byte 1024 (zero-based) | 6564 | 7BACEF2A |
| Bit 0 of the last signature byte | 6564 | 41B5F24C |

After both attempts, the active application, backup record, candidate
record and eight flag bytes matched the original v7 captures byte for
byte. Both stored Ed25519 signatures verified with the bench public key.

If the handshake times out, hold KEY, tap RESET, then release KEY and retry.
The CH343 stays on its existing port while the Blackpill resets.
