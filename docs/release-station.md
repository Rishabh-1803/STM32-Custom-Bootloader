# Detached F411 release signing

This is an offline handoff for the ordinary signed format. The desktop updater, build runner and release_station.py receive no private signing keys. Tests use temporary Ed25519 keys. They demonstrate host policy rotation, not device revocation, key custody or a production deployment. The encrypted bench profile still uses separate development tooling.

## Operator setup

On separately administered stations provision two different Ed25519 identities. Keep the firmware signer offline and limit access to its signing interface. The approver independently checks the reviewed build hash and target. Install an authenticated, operator-controlled policy on both stations. Do not accept policy files from build requests. Use these JSON fields.

| Field | Value |
| --- | --- |
| signer | Active release public key, 32 raw bytes as hex |
| approver | Independent approval public key, same encoding |
| retired | Array of retired public key hex strings |
| last_approved | Highest approved version as an integer, zero initially |

Provision a separate loader build with the selected release public key and independently verify its fingerprint. Keep the original development header intact for the station's bench-key exclusion check. The current Blackpill trusts only its development key. Changing this policy cannot replace a board's trust anchor.

## Release procedure

Run each command from a reviewed checkout on the corresponding station. The example version is illustrative.

1. Build host runs `python tools/release_station.py prepare 11 App_Blink.bin request.bin`. Record the source commit, toolchain and independently verified binary hash.
2. Reviewer runs `python tools/release_station.py statement request.bin policy.json review.bin`. Check the displayed payload hash, version and signer fingerprint against the release record. Use the independent approver to sign the exact review.bin bytes with Ed25519, producing a raw 64-byte approval.sig.
3. Isolated signer runs `python tools/release_station.py authorize request.bin policy.json approval.sig approved.bin`. Sign only the resulting approved.bin using the firmware key and raw Ed25519, producing firmware.sig. Ensure the signing interface cannot be called directly by request submitters. Keep the output directory private to prevent replacement between verification and signing.
4. Run `python tools/release_station.py assemble approved.bin policy.json approval.sig firmware.sig release`. Both signatures must verify. Require a fresh output directory. Archive the request, trusted policy snapshot, release.signed and audit.json alongside operator identities, UTC time, review reference and signing service logs in an independently controlled append-only store.
5. Serialize releases and advance last_approved in the authoritative registry before distribution. The tool reads a snapshot. It cannot prevent rollback of that snapshot or concurrent approvals. Never reuse a version for a different payload.

## Rotation and recovery

Pause distribution, record the last known good version and retire the affected public key on both stations. Provision a replacement with separate custody and require fresh authorization. For a compromised firmware key, quarantine old devices until trusted physical reprovisioning and rejection of the old signer are demonstrated. A compromised key cannot authenticate its own replacement safely. Restore policy and audit records from a trusted backup with independent review. Test a known good image, a retired signature and a stale approval before resuming.

Run `python -B -m unittest discover -s tools -p test_release_station.py -v` for the disposable-key rehearsal. Real approval enforcement, audited custody, lost-key recovery and on-device rotation remain open in [#12](https://github.com/Rishabh-1803/STM32-Custom-Bootloader/issues/12).
