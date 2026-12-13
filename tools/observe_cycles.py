"""Check digital rail and PC13 observations from the ESP32-S3 RAM fixture."""
import argparse
import binascii
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tempfile

from bench_run import expect
from verify_recovery import PUBLIC_HEADER, load_key, verify_package


def analyze(frame, cycle):
    tag = "TRACE" if cycle else "BASE"
    if not isinstance(frame, str):
        raise ValueError("Expected a serial frame")
    fields = frame.split(" ")
    if len(fields) != 3 or fields[0] != tag:
        raise ValueError(f"Missing {tag} frame or controller error")
    samples, crc = fields[1:]
    if len(samples) != (600 if cycle else 200) or set(samples) - set("0123"):
        raise ValueError("Malformed or incomplete samples")
    if f"{binascii.crc_hqx(samples.encode(), 0):04X}" != crc:
        raise ValueError("Bad sample CRC")
    rail = [c >= "2" for c in samples]
    if cycle:
        # Allow 500 ms to discharge and 500 ms to recover.
        if any(rail[25:100]):
            raise ValueError("Rail did not stay low during the cut")
        if not all(rail[125:]):
            raise ValueError("Missing or unstable power after release")
        start = 250  # Ignore startup transitions for three seconds.
    else:
        if not all(rail):
            raise ValueError("Rail unstable before cycle")
        start = 0
    edges = [i for i in range(start + 1, len(samples)) if samples[i] != samples[i-1]]
    if len(edges) < (5 if cycle else 3):
        raise ValueError("Missing blink transitions")
    if (edges[0] - start > 65 or len(samples) - edges[-1] > 65 or
            any(not 40 <= b - a <= 60 for a, b in zip(edges, edges[1:]))):
        raise ValueError("Unexpected blink cadence or stalled application")
    return {"edges_ms": [i * 20 for i in edges], "rail_low_samples": rail.count(False)}


def observe(port, count, record):
    if not 1 <= count <= 20:
        raise ValueError("Expected 1..20 cycles")
    for index in range(1, count + 1):
        port.write(b"ID?\n")
        expect(port, b"F411-RELAY-1")
        for cycle in (False, True):
            stage = "cycle" if cycle else "baseline"
            record("request", index=index, stage=stage)
            port.write(b"TRACE 2000\n" if cycle else b"BASE?\n")
            raw = port.read_until(b"\n", 640)
            if not raw.endswith(b"\n"):
                raise OSError("Incomplete controller reply. Inspect the fixture before retrying.")
            frame = raw.rstrip(b"\r\n").decode("ascii")
            record("samples", index=index, stage=stage, frame=frame)
            metrics = analyze(frame, cycle)
            record("accepted", index=index, stage=stage, **metrics)


def replay(rows, expected):
    rows = iter(rows)
    def take(event, **fields):
        row = next(rows, None)
        expected_fields = dict(event=event, **fields)
        if not isinstance(row, dict) or any(
                type(row.get(k)) is not type(v) or row[k] != v
                for k, v in expected_fields.items()):
            raise ValueError(f"Expected {event} {fields}")
        return row

    count = take("start", package_sha256=expected)["count"]
    if type(count) is not int or not 1 <= count <= 20:
        raise ValueError("Invalid cycle count")
    for index in range(1, count + 1):
        for stage in ("baseline", "cycle"):
            take("request", index=index, stage=stage)
            frame = take("samples", index=index, stage=stage)["frame"]
            metrics = analyze(frame, stage == "cycle")
            accepted = take("accepted", index=index, stage=stage, **metrics)
            if any(type(t) is not int for t in accepted["edges_ms"]):
                raise ValueError("Invalid edge time")
    take("finished")
    if list(rows):
        raise ValueError("Unexpected trailing records")
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path, help="Expected signed blink reference")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--port")
    mode.add_argument("--replay", type=Path)
    parser.add_argument("--armed", action="store_true")
    parser.add_argument("--count", type=int, choices=range(1, 21), default=1)
    args = parser.parse_args()
    if bool(args.port) != args.armed:
        parser.error("Live mode requires --armed. Replay must be disarmed.")
    try:
        data = args.package.read_bytes()
        version, _ = verify_package(data, load_key(PUBLIC_HEADER))
        expected = hashlib.sha256(data).hexdigest()
        if args.replay:
            with args.replay.open(encoding="utf-8") as f:
                count = replay((json.loads(line) for line in f), expected)
            print(f"Replay matched {count} cycle(s) for reference v{version}.")
            return
        import serial
        root = Path(".build/bench")
        root.mkdir(parents=True, exist_ok=True)
        log = Path(tempfile.mkdtemp(dir=root, prefix="observe-")) / "events.jsonl"
        print(log.resolve(), flush=True)
        with log.open("x", encoding="utf-8") as stream:
            def record(event, **values):
                utc = datetime.now(timezone.utc).isoformat()
                print(json.dumps(dict(event=event, utc=utc, **values)), file=stream, flush=True)
                if event == "accepted":
                    print(values["index"], values["stage"], "accepted", flush=True)
            record("start", package_sha256=expected, version=version, count=args.count,
                   port=args.port, interval_ms=20)
            try:
                port = serial.Serial(None, 115200, timeout=16, write_timeout=2)
                port.dtr = port.rts = False
                port.port = args.port
                with port:
                    port.reset_input_buffer()
                    observe(port, args.count, record)
            except (ValueError, OSError, KeyboardInterrupt) as error:
                record("aborted", reason=repr(error))
                raise
            record("finished")
        print("Observed the rail transitions and blink cadence. Verify firmware separately by SWD.")
    except (KeyError, TypeError, ValueError, OSError, KeyboardInterrupt) as exc:
        parser.exit(1, f"Stopped: {exc}\n")


if __name__ == "__main__":
    main()
