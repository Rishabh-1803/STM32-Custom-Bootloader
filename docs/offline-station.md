# Offline firmware signing station

The station signs the ordinary F411 package format. The existing Blackpill uses its private encrypted v10 profile. Leave that board unchanged. No part of this workflow flashes hardware or replaces an installed public key.

## Run the project demo

From the checkout on Windows or Linux, with Python 3.10+ and cryptography 44 or later installed, run this command.

```powershell
python -B tools/offline_station.py demo
```

The demo generates four temporary encrypted Ed25519 key pairs, approves and signs synthetic v11, rotates the firmware key, rejects it on a second request, verifies the replacement signature for v12 and reopens a copy of the registry. It checks the restored version and retirement list and cleans up the temporary directory on normal exit. No board, personal credentials or production files are used. These synthetic versions do not indicate a device upgrade.

The portable demo does not disable the host network. For the disconnected rehearsal, the [GitHub workflow](../.github/workflows/offline-station.yml) builds a small Linux image, then runs the demo as a non-root user with a read-only filesystem, ephemeral temporary storage, no added mounts, all capabilities dropped and networking disabled.

## How a release moves through the station

| Operation | Credential | Result |
| --- | --- | --- |
| policy | Administrator | Authorizes the signer and approver against the previous audit checkpoint. |
| approve | Approver | Checks the requested version and independently reviewed application digest. Reserves that exact signed-header input and its approval. |
| sign | Firmware signer | Checks the pending request, approval and role under one SQLite write lock. Records the verified signature before making a package available for export. |
| audit | Pinned administrator public key and latest checkpoint | Replays the history, checks its signatures and prints the floor and any pending request. |
| export | Same public inputs as audit | Writes the last accepted release, audit information and checkpoint to a new directory. |

A request file is used only for approval. Replacing it afterwards cannot change the bytes selected for signing. A stale checkpoint, wrong role, wrong version or changed payload stops the operation. A second signing process cannot consume the same reservation. The published package contains the firmware signature. The separate approval and registry history stay with the station.

## Optional operator rehearsal on Linux

These steps are for a separate lab environment. They are unnecessary for completing the single-board project. The commands use Bash and Docker. Build from a reviewed checkout before handling secrets. Review the files in the Docker build allowlist and supply no credentials to the build.

```bash
docker build -f bench/station/Dockerfile -t f411-station .
docker run --rm --network none --read-only --cap-drop ALL \
  --security-opt no-new-privileges --tmpfs /tmp:rw,noexec,nosuid,nodev,size=16m \
  --entrypoint python f411-station -B -c 'import offline_station as s; s.require_offline(); s.demo()'
```

For persistent test keys, use a fresh private directory outside Git on a trusted, encrypted filesystem. Keep the host free of cloud sync and shared folders. The examples below use one lab operator. They demonstrate role-specific mounts. A person controlling Docker or the host can still access the directories.

```bash
umask 077
lab=$(mktemp -d "$HOME/f411-lab.XXXXXXXX")
mkdir "$lab"/{state,public,admin,reviewer,signer,replacement}
station() {
  local role=$1
  shift
  local mounts=()
  if [ "$role" != public ]; then
    local access=ro
    if [ "$1" = keygen ]; then access=rw; fi
    mounts+=(-v "$lab/$role:/role:$access")
  fi
  docker run --rm -it --network none --read-only --cap-drop ALL \
    --security-opt no-new-privileges --user "$(id -u):$(id -g)" \
    --tmpfs /tmp:rw,noexec,nosuid,nodev,size=16m \
    -v "$lab/state:/state:rw" -v "$lab/public:/public:ro" \
    "${mounts[@]}" f411-station "$@"
}
```

For each identity choose a separate strong passphrase. Enter it only at the hidden prompt. Back up the encrypted PEM and passphrase separately. Verify the public fingerprints against the role owners' records. Keep the administrator public key independently pinned. Never replace it with a key from a release request.

```bash
for role in admin reviewer signer; do
  station "$role" keygen /role/identity || break
  cp -n "$lab/$role/identity/key.pub" "$lab/public/$role.pub"
done
base=(/state/station.db /public/admin.pub)
station admin policy "${base[@]}" genesis /role/identity/key.pem \
  /public/signer.pub /public/reviewer.pub --initial-floor 10
```

After every successful policy, approval or signing operation, archive the printed checkpoint independently. Set the next command's checkpoint variable from that archive. Stop on errors. Only use genesis on first creation.

For a lab release, prepare an unsigned request on the build computer with `python tools/release_station.py prepare 11 App_Blink.bin request.bin`. Transfer just the request into the lab state directory. Review the original application and its SHA-256 independently. The payload hash below is for App_Blink.bin alone. The actual version must exceed both the accepted and the previously reserved versions.

```bash
# Set policy_head and payload_hash from independent records.
station reviewer approve "${base[@]}" "$policy_head" /role/identity/key.pem \
  /state/request.bin 11 "$payload_hash"
# Record the new checkpoint as reserved_head before signing.
station signer sign "${base[@]}" "$reserved_head" /role/identity/key.pem
# Record the new checkpoint as accepted_head before export.
station public audit "${base[@]}" "$accepted_head"
station public export "${base[@]}" "$accepted_head" /state/release-11
```

After export, compare the package digest with the accepted audit record. If export fails, retry using the same accepted checkpoint and a new output directory. Do not sign again. Export is allowed only when the latest event is a release. Archive each release before starting another operation.

## Rotation, revocation and recovery

Generate the replacement key in its own directory, verify its public fingerprint independently, then authorize the policy change. Use the latest independently archived checkpoint.

```bash
station replacement keygen /role/identity
cp -n "$lab/replacement/identity/key.pub" "$lab/public/replacement.pub"
station admin policy "${base[@]}" "$accepted_head" /role/identity/key.pem \
  /public/replacement.pub /public/reviewer.pub
```

Archive the new checkpoint. Use the replacement role for subsequent signing. A changed identity stays retired in this registry. Any pending request is canceled and its version remains consumed. Approver rotation uses the same policy command with a fresh reviewer public key. The administrator root is pinned for the whole history. Loss or compromise of that root requires a separate trust recovery decision.

Back up the closed registry after each operation. To rehearse recovery, restore a copy in a separate trusted directory and run audit with the independently archived checkpoint. If audit fails, stop distribution. Do not reset the database to genesis. A checkpoint lost during an interrupted commit requires manual reconciliation.

## Limits

The Linux check requires only the loopback interface to be present. Docker supplies the network and mount restrictions. A compromised host, copied database and checkpoint, or someone with direct access to decrypted keys can bypass these controls. The append-only history is enforced by the software and independently checked against a saved digest. The station supplies no hardware-backed custody, guaranteed memory erasure, remote attestation or automatic revocation on existing boards.

The [detached signing guide](release-station.md) is an alternative lower-level workflow. Use one authoritative registry and a single workflow for each release.
