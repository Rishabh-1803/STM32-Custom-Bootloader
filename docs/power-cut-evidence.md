# STM32F411 power interruption tests

The [v10 relay test](relay-v10.md) records a separate set of monitored cold starts. The manual v5/v6 tests below paused at specific recovery checkpoints.

All five tests passed on the 512 KiB Blackpill (device ID 0x431) using ST-Link power, OpenOCD hardware write watchpoints and STM32CubeProgrammer 2.24.0 hot-plug readback.

| Phase | State before power removal | Result after power returned |
| --- | --- | --- |
| Install v6 over v5 | Watchpoint at 0x080103FC. First 1,024 bytes matched v6 and 5,412 were erased. | Restored v5 |
| Restore v5 | Recreated the captured partial v6 image. Watchpoint at 0x080107FC. First 2,048 bytes matched v5 and 4,436 were erased. | Restored v5 again |
| Trial entry | Hardware breakpoint at 0x080107F0. All 6,436 bytes matched v6. The trial was marked tried and unconfirmed. | Restored v5 |
| After confirmation | Watchpoint at 0x08065004. The health marker was set while the signed v5 backup was still intact. | Promoted v6 |
| Backup promotion | Watchpoint at 0x080407FC. Bytes 4 through 2,047 matched v6. The four-byte commit marker and remaining 4,484 bytes were erased. | Rebuilt the complete v6 backup |

The first three post-boot captures were identical. Active flash at 0x08010000 matched the v5 payload. Sector 6 retained the signed v5 backup at 0x08040000. Sector 7 retained the signed v6 candidate at 0x08060000. The words at 0x08065000 were 0x54524931 (tried) and 0xFFFFFFFF (unconfirmed).

In both tests following confirmation, the 6,436 active bytes matched the v6 trial payload. Both backup and candidate matched the full 6,532-byte v6 record. The words were 0x54524931 and 0x4F4B4131 (healthy). SHA-256 of the eight flag bytes was `6d4f4c897e5d21794cbec401875ff683e5c16f289c10e4a3d53dd723a828b717`.

The promotion test restored the v5 backup while retaining the confirmed v6 candidate, then interrupted the bootloader as it rebuilt sector 6. SHA-256 of the 6,532-byte partial record was `c613dfbc36d10ad8412da8dbda256c9839e4933f7d16e31c59f2402d4eaeed18`.

## SHA-256 evidence

The first four rows identify the bootloader reference and pre-cut captures. The last four apply to the first three post-boot captures.

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| cut-loader-check.bin | 32552 | 2e1bf456ec567ec26055c359305499f996ea1a33a9ccf41af88e2838d0642eef |
| cut-checkpoint.bin | 6436 | d945ac2ce3365114e2f7218fb21fe3885ffbeeb1427013e555fb06e0f47dbad4 |
| restore-checkpoint.bin | 6484 | 19c55a2cf93e93451fbf267f2d6b97d59649ea42a2a070b282da36887657274c |
| trial-entry.bin | 6436 | b7cc8922383eaf7bd1b32d4a14b5cdd90ad92fcefb96f8715eae7efde071d4f7 |
| active.bin | 6484 | 52993f321aa4888a7776afd7c2d135bc2094326ab2f0c37fd15edcf83c3893c0 |
| backup.bin | 6580 | e8e8d2d1a6b0ef5221accc78141d54295160c0cee01dd96dcda733337afd9366 |
| candidate.bin | 6532 | 1bc5b4a95b368969eb70841f0779dbfeca2dee9fcdf0315f1b356adfaa55bca2 |
| flags.bin | 8 | e135335dcc6313b4c68222a8d1bae4e93809c19fa6850061704f78a3355f8ad3 |

Power was removed with the CPU halted between writes or at the v6 reset handler. Interruptions during an erase, a single programming pulse, or the health-word write itself require separate tests. See [trial and rollback](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/issues/5) and [release qualification](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/issues/6).

## Active application recovery

Both reset tests passed on the STM32F411 with v6 confirmed. OpenOCD captured each fault before reset and the restored application five seconds after reset.

| Fault | SHA-256 of the pre-reset capture |
| --- | --- |
| Bit 0 flipped at 0x08010400, the only difference across 6,436 bytes | `36a4bdb21f996226c5459c3ecefe4042403c806a9e90f00ac21a2fe9b5cfc281` |
| All 65,536 bytes of sector 4 read as 0xFF after erase completed | `71189f7fb6aed638640078fba3a35fda6c39c8962e74dcc75935aac948da9063` |

Both restored payloads and the final SWD readback matched the v6 payload byte for byte (SHA-256 `b7cc8922383eaf7bd1b32d4a14b5cdd90ad92fcefb96f8715eae7efde071d4f7`). The backup and candidate each matched the signed 6,532-byte v6 record. Both trial and health markers were intact. Power loss while the erase operation is in progress remains a separate qualification item.
