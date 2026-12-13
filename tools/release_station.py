"""Prepare and assemble detached Ed25519 signatures for F411 release stations."""
import argparse
import hashlib
import json
import struct
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from sign_image import HEADER, MAGIC, TARGET
from verify_recovery import PUBLIC_HEADER, load_key, verify_package


def digest(data):
    return hashlib.sha256(data).hexdigest()


def request(image, version):
    if not 8 <= len(image) <= 16304 or not 1 <= version <= 0xffffffff:
        raise ValueError("Invalid image size or version")
    sp, pc = struct.unpack_from("<II", image)
    if not 0x20000000 < sp <= 0x20020000 or sp & 7:
        raise ValueError("Invalid stack")
    if not pc & 1 or not TARGET <= (pc & ~1) < TARGET + len(image):
        raise ValueError("Invalid entry")
    return HEADER.pack(MAGIC, TARGET, version, len(image)) + image


def policy_keys(policy):
    # Policy is installed by the operator, never supplied by the build request.
    raw = [bytes.fromhex(policy[field]) for field in ("signer", "approver")]
    keys = [Ed25519PublicKey.from_public_bytes(k) for k in raw]
    if raw[0] == raw[1] or load_key(PUBLIC_HEADER).public_bytes_raw() in raw:
        raise ValueError("Separate signing, approval and bench keys required")
    retired = {bytes.fromhex(x) for x in policy["retired"]}
    if retired.intersection(raw):
        raise ValueError("Retired key")
    return keys


def authorization(message, policy):
    signer, _ = policy_keys(policy)
    if len(message) < 24 or len(message) > 16320:
        raise ValueError("Invalid request size")
    _, _, version, _ = HEADER.unpack_from(message)
    if request(message[HEADER.size:], version) != message:
        raise ValueError("Malformed F411 request")
    floor = policy["last_approved"]
    if type(floor) is not int or not 0 <= floor < version:
        raise ValueError("Version must exceed the operator floor")
    return (b"F411-RELEASE-APPROVAL-v1\0" + signer.public_bytes_raw()
            + hashlib.sha256(message).digest())


def approve_check(message, policy, approval):
    statement = authorization(message, policy)
    signer, approver = policy_keys(policy)
    approver.verify(approval, statement)
    return signer


def assemble(message, policy, approval, signature):
    signer = approve_check(message, policy, approval)
    signed = message + signature
    version, image = verify_package(signed, signer)
    if image != message[HEADER.size:] or len(signature) != 64:
        raise ValueError("Unexpected detached signature or payload")
    return signed, {
        "format": "F411", "version": version, "target": hex(TARGET),
        "payload_sha256": digest(image), "package_sha256": digest(signed),
        "signer_sha256": digest(signer.public_bytes_raw()),
        "approver_sha256": digest(bytes.fromhex(policy["approver"])),
        "approval_hex": approval.hex(), "previous_floor": policy["last_approved"],
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cmds = cli.add_subparsers(dest="mode", required=True)
    for mode in ("prepare", "statement", "authorize", "assemble"):
        cmd = cmds.add_parser(mode)
        if mode == "prepare":
            cmd.add_argument("version", type=int)
        cmd.add_argument("source", type=Path)
        if mode != "prepare":
            cmd.add_argument("policy", type=Path)
        if mode in ("authorize", "assemble"):
            cmd.add_argument("approval", type=Path)
        if mode == "assemble":
            cmd.add_argument("signature", type=Path)
        cmd.add_argument("output", type=Path)
    args = cli.parse_args()
    try:
        data = args.source.read_bytes()
        if args.mode == "prepare":
            result = request(data, args.version)
        else:
            policy = json.loads(args.policy.read_text(encoding="utf-8"))
            if args.mode == "statement":
                result = authorization(data, policy)
                print("Version", HEADER.unpack_from(data)[2], "payload SHA-256", digest(data[16:]))
            elif args.mode == "authorize":
                approve_check(data, policy, args.approval.read_bytes())
                result = data
            else:
                result, audit = assemble(data, policy, args.approval.read_bytes(),
                                         args.signature.read_bytes())
                args.output.mkdir(exist_ok=False)
                (args.output / "audit.json").write_text(
                    json.dumps(audit, indent=2) + "\n", encoding="ascii")
                args.output = args.output / "release.signed"
        with args.output.open("xb") as dest:
            dest.write(result)
        print(args.mode, "SHA-256", digest(result))
    except (OSError, ValueError, KeyError, TypeError, InvalidSignature) as exc:
        cli.exit(1, f"Stopped: {exc or 'invalid signature'}\n")


if __name__ == "__main__":
    main()
