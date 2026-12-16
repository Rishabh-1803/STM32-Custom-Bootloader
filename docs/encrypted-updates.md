# Encrypted transport on the development board

The STM32F411 USB bench passed the physical checks for issue #11. The ordinary build and public releases through v0.3.0 accept the original signed format. The optional encrypted-only build accepts F4E1 for **new saves**. Both profiles boot the same signed records already on the board. A RAM-only transfer reports the wire CRC and cannot demonstrate decryption.

## STM32F411 USB bench results

The private build from c80f19a occupied 35,572 bytes. ST-Link readback matched the loader and the other 448 KiB remained unchanged. The v7 application continued blinking. Ten consecutive v7 USB RAM transfers returned CRC32 36B2C2DA. The desktop updater also transferred v7 and encrypted v8 to RAM.

| USB save request | Bytes | Wire CRC32 | Device reply |
| --- | ---: | --- | --- |
| Signed envelope made with a different transport key | 6672 | A1B7BEBA | FAILED |
| Modified ciphertext | 6672 | E8265B73 | FAILED |
| Modified outer signature | 6672 | 8EEDC2EA | FAILED |
| Last byte removed | 6671 | 5C4763B2 | FAILED |
| Ordinary signed v8 | 6564 | 7CF5AC1D | FAILED |
| Correct encrypted v8 | 6672 | F9EAF27C | SAVED |

A full 524,288-byte readback after the five rejections matched the pre-test image byte for byte. After the valid save and reset, both stored records matched the original signed v8 package. The active application matched its 6,484-byte payload and both trial and health markers were set. v7 and v8 used identical application bytes, so the version evidence comes from the signed records.

### Recovery and subsequent update

Starting from the verified v8 capture, the loader saved encrypted v9 (198 wire bytes, CRC32 22C377CD). This signed 10-byte watchdog fixture loops without marking health. The operator observed repeated blinking return before disconnecting USB. After switching to ST-Link, the readback showed the v8 application and signed v8 backup with the v9 candidate tried and unconfirmed.

The next encrypted update, v10 (6,672 wire bytes, CRC32 0FE11F43), returned SAVED. Blinking resumed under USB power. The final SWD capture matched the expected signed v10 package in both records, its payload in the active slot and the trial and health markers. The loader remained unchanged. These observations cover recovery across the test sequence. Switching power for readback adds a boot, so the capture alone cannot establish reset timing or cause.

## Boundaries

- The outer Ed25519 signature lets the desktop updater verify the sender and metadata without knowing the transport key. The computer that creates the encrypted package still has access to the plaintext.
- ChaCha20-Poly1305 protects the signed update during distribution and transfer. The decrypted signed record remains readable in flash. This does not provide storage encryption or protected rollback.
- The private development loader embeds a 32-byte symmetric key. A reader with firmware or debug access can extract it. Keep private build files, maps, dumps and key files away from public artifacts. Never use a production key with this profile.
- Use a fresh random key per development board and independent Ed25519 keys. Never reuse a nonce with the same key. The signer generates a fresh 96-bit nonce for every package. Restrict this profile to small bench runs.
- No key is needed to run the ordinary build or to download the existing releases. The optional ESP32 relay is unrelated to decryption.

## Private bench build

On the trusted signing machine, from the repository root, create the key once in a private folder outside Git. Restrict access to your account and keep a separate protected backup. This example refuses to replace an existing key.

```powershell
$transport = Join-Path $HOME 'blackpill-transport.key'
python -c "import os,sys; f=open(sys.argv[1],'xb'); f.write(os.urandom(32)); f.close()" $transport
python tools/build_firmware.py --transport-key $transport
```

Use Arm GNU Toolchain on PATH or supply the existing `--toolchain-bin` option. Only proceed after a successful build. The private output is under `.build/private-firmware/`. The CI build uses a throwaway key and uploads only the ordinary public profile.

For an already provisioned board confirmed at v7, prepare an exact signed reference and encrypted candidate using the same immutable application binary. Substitute the actual version and matching PEM. Add `--encrypted` to each signing command if the signing PEM is passphrase-protected. That flag concerns PEM storage only.

```powershell
$out = '.build/private-firmware'
$key = '.bench-keys/development.pem'
$header = 'Bootloader/Core/Inc/bench_public_key.h'
python tools/sign_image.py "$out/App_Blink.bin" "$out/v8.signed" --version 8 --key $key --key-header $header
python tools/sign_image.py "$out/App_Blink.bin" "$out/v8.enc" --version 8 --key $key --key-header $header --transport-key $transport
python tools/verify_package.py "$out/v8.enc" --current-version 7
```

## Physical acceptance checklist

1. Capture the current loader and complete active, backup, candidate and flag evidence. Confirm the recovery package and ST-Link restore path. Keep these captures private.
2. Install the private loader only on the intended STM32F411 bench board, preserving the already provisioned application and sectors 4 through 7. Verify the loader and confirm the baseline still boots.
3. With a recoverable baseline, exercise wrong-key, modified, truncated and ordinary signed inputs. Check the device's refusal and compare before/after captures. A desktop refusal alone does not test the device.
4. Transfer the correct encrypted package. Keep power connected through staging. Reset with KEY released and observe the trial and promotion. Check the exact inner plaintext record using `python tools/check_promotion.py .build/private-firmware/v8.signed`. Keep UART and USB evidence distinct.
5. Repeat the recovery test with an unconfirmed trial. Record versions, build hashes and observed states. Never upload the private loader or transport key.

## F4E1 format

The first 28 bytes contain little-endian fields using Python struct format `<4sIII12s`. They are magic F4E1, target 0x08010000, version, inner length and nonce. The complete header is authenticated as associated data. It is followed by ciphertext of the original F411 signed package, a 16-byte authentication tag and a 64-byte Ed25519 signature over everything preceding the signature. The inner and outer target and version must match. The 16,384-byte wire limit leaves 16,196 bytes for the application. The receiver recomputes the stored record CRC from the signed inner bytes.
