"""Run one independent bench phase and record JSON Lines evidence."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import time

from check_promotion import check
from update_session import prepare, transfer
from verify_recovery import PUBLIC_HEADER, load_key


def expect(port, message):
    reply = port.readline().rstrip(b"\r\n")
    if reply != message:
        raise OSError(f"Expected {message!r}, received {reply!r}. Inspect fixture before retrying.")


def cycles(port, count, record):
    for index in range(1, count + 1):
        port.write(b"ID?\n")
        expect(port, b"F411-RELAY-1")
        record("cycle_requested", index=index)
        port.write(b"CYCLE 2000\n")
        expect(port, b"CUT REQUESTED")
        expect(port, b"SEQUENCE ENDED")
        record("controller_sequence_ended", index=index, boot_verified=False)


def run(args, record):
    if args.phase == "relay":
        import serial
        with serial.Serial(args.port, 115200, timeout=16, write_timeout=2) as port:
            time.sleep(3)
            port.reset_input_buffer()
            cycles(port, args.count, record)
        return "Controller commands complete. Power and boot require separate evidence."
    if args.phase == "promotion":
        data = args.package.read_bytes()
        record("input", sha256=hashlib.sha256(data).hexdigest())
        return check(data, load_key(PUBLIC_HEADER), capture=args.capture, output=args.folder)
    job = prepare(args.package, port=args.port, uart=args.uart)
    record("verified_package", report=job.report)
    for index in range(1, args.count + 1):
        result = transfer(job, None, lambda line: record("receiver_crc", index=index, reply=line))
        record("ram_complete", index=index, result=result)
    return f"PASS {args.count} RAM transfer(s). No save command sent."


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="phase", required=True)
    ram = commands.add_parser("ram", help="repeat verified transfers without flash writes")
    ram.add_argument("--uart", action="store_true")
    relay = commands.add_parser("relay", help="only for a validated, isolated low-voltage fixture")
    relay.add_argument("--armed", action="store_true", required=True)
    for command in (ram, relay):
        command.add_argument("port")
        command.add_argument("--count", type=int, default=1, choices=range(1, 21), metavar="1..20")
    promotion = commands.add_parser("promotion", help="check an exact package by SWD or capture replay")
    promotion.add_argument("--capture", type=Path)
    for command in (ram, promotion):
        command.add_argument("package", type=Path)
    args = parser.parse_args()
    root = Path(".build/bench")
    root.mkdir(parents=True, exist_ok=True)
    args.folder = Path(tempfile.mkdtemp(prefix=args.phase + "-", dir=root))
    output = args.folder / "events.jsonl"
    print(output.resolve(), flush=True)
    with output.open("x", encoding="utf-8") as stream:
        def record(event, **fields):
            row = dict(utc=datetime.now(timezone.utc).isoformat(), event=event, **fields)
            print(json.dumps(row, default=str), file=stream, flush=True)
        record("start", options=vars(args))
        try:
            summary = run(args, record)
        except (OSError, ValueError, subprocess.SubprocessError, KeyboardInterrupt) as error:
            record("aborted", reason=repr(error))
            parser.exit(1, f"Stopped: {error}\n")
        record("finished", summary=summary)
        print(summary)


if __name__ == "__main__":
    main()
