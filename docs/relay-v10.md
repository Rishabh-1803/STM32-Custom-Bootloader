# Monitored v10 cold starts on the STM32F411

On 15 December 2026 the 512 KiB Blackpill resumed blinking after all six normal relay cycles. A separate run deliberately held PA0 KEY through power restoration. The 3.3 V rail returned, but PC13 stayed low. The host detected the missing blink and stopped before a second cut. Releasing KEY and resetting restored the application.

## Replay the captured signals

From the repository root with the [host dependencies](bench-checkpoint.md) installed, run this command. No board or private file is required.

```powershell
python -B -m unittest discover -s tools -p test_v10_cycles.py -v
```

The [three logs and report](../fixtures/relay-v10/) preserve the run data. The test reconstructs Windows CRLF line endings for the original SHA-256 values, checks the recorded version and controller digest, recalculates frame CRCs and checks the samples against the acceptance rules. An abort only passes the negative test if the baseline was valid, power returned, the heartbeat was absent and the host sent no second request.

| Log | Requested | Observed |
| --- | ---: | --- |
| first.jsonl | 1 | 1 normal cold start |
| fault.jsonl | 2 | 1 cut with KEY held. The host aborted before the next cut. |
| five.jsonl | 5 | 5 consecutive normal cold starts |

All seven traces began with one high rail sample, followed by 100 low samples and 499 high samples at 20 ms intervals. Each normal trace had seven PC13 transitions in the final seven seconds, from 5,480 to 11,480 ms after trace start, spaced 1,000 ms apart. This window excludes initial startup. The first counted edge does not measure boot time.

## Physical setup

The [ESP32-S3 controller](../bench/relay_ram/README.md) ran from RAM using the COM bridge at 115200 baud. The fixture source matched the [tested revision](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/tree/49f3e68f31df5d6b3d8e0bf00252f3be9562f56c/bench/relay_ram). The controller used GPIO4 and an external NPN driver for the low-trigger CW-020 relay. The normally closed contact switched the sole 5 V input of the Blackpill. GPIO5 sampled the 3.3 V rail and GPIO6 sampled PC13 through separate resistor networks. A 1 kOhm resistor discharged the 3.3 V rail. The target had no USB, UART or SWD connection during cycling.

With the contacts isolated, the operator confirmed that COM to NC opened on assertion, COM to NO closed and both returned to their original states. The first dummy-load attempt stopped at 0.3 V during the cut, outside the 0.10 V limit. The operator recorded the following readings separately from the automatic traces during nominal 15-second meter checks in the completed run.

| Measurement | Before | During | After |
| --- | ---: | ---: | ---: |
| Switched 5 V dummy load | 5 V | 0 V | 5 V |
| Blackpill 3.3 V | 3.3 V | 0 V | 3.3 V |
| Blackpill 3.3 V with both sense leads | 3.3 V | 0 V | 3.3 V |

## What the flash checks establish

ST-Link and STM32CubeProgrammer 2.24.0 captured the four regions below before and after the entire session. Both sets passed the [offline audit](../tools/audit_cycles.py) against the same Ed25519-signed v10 package. Both backup and candidate contained that exact package. The active bytes matched its payload and the tried and healthy words were intact.

| Item | Bytes | SHA-256 |
| --- | ---: | --- |
| Signed v10 reference | 6,564 | `7192efc9f042b4f22f460df2c167271424dfb8f7efba3dc0c2f3de54c28bded3` |
| Active application | 6,484 | `52993f321aa4888a7776afd7c2d135bc2094326ab2f0c37fd15edcf83c3893c0` |
| Backup and candidate, each | 6,580 | `daf4e27d652b88d98faee64ce1e809e4d0ecd25fed77c8a640548ca1c675c9b0` |
| Health flags | 8 | `6d4f4c897e5d21794cbec401875ff683e5c16f289c10e4a3d53dd723a828b717` |

The private reference and SWD captures stayed on the bench computer. Public replay checks the unsigned observations and recorded hashes. Repeating the signature and byte comparisons requires the original files. Moving back to ST-Link power caused another boot. The readbacks cover selected regions at two points in time and cannot identify the firmware on every intermediate boot.

These measurements cover cold starts with an already confirmed application. There was no active update or flash-operation timing marker. Power loss during an erase, program pulse or confirmation write remains unqualified. See the separate [manual recovery checkpoints](power-cut-evidence.md).
