"""Exercise actual RAM fixture code on simulated pins and ticks."""
import binascii
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock

from observe_cycles import analyze, observe, replay


def frame(s, tag="TRACE"):
    return f"{tag} {s} {binascii.crc_hqx(s.encode(), 0):04X}"


BLINK = "2"*50 + "3"*50
BASE = frame(BLINK*2, "BASE")
TRACE = frame("0"*100 + BLINK*5)


class ObservationTests(unittest.TestCase):
    def test_rejects_faults(self):
        for sample in (BLINK*6, "0"*600, "0"*100+"2"*500, "0"*100+BLINK*4+"2"*100,
                       "0"*100+"23"*250,
                       "0"*100+BLINK*3+"0"+BLINK[1:]+BLINK, "0"*599):
            with self.subTest(sample=sample[:10]), self.assertRaises(ValueError):
                analyze(frame(sample), True)
        for damaged in (TRACE[:-1], "TIMING ERROR", BASE, TRACE+" ", TRACE.replace("0","1",1)):
            with self.assertRaises(ValueError):
                analyze(damaged, True)

    def test_baseline_required_and_no_repeat(self):
        for frames, commands in [([b"RAIL LOW\n"], 2), ([b"short"], 2),
                                 ([(BASE+"\n").encode(), b"TIMING ERROR\n"], 3)]:
            port = Mock()
            port.readline.return_value = b"F411-RELAY-1\n"
            port.read_until.side_effect = frames
            with self.assertRaises((OSError, ValueError)):
                observe(port, 5, Mock())
            self.assertEqual(port.write.call_count, commands)

    def test_replay(self):
        rows = [dict(event="start", count=2, package_sha256="expected")]
        def record(event, **fields):
            rows.append(dict(event=event, **fields))
        port = Mock()
        port.readline.return_value = b"F411-RELAY-1\n"
        port.read_until.side_effect = [(s+"\n").encode() for s in (BASE, TRACE)*2]
        observe(port, 2, record)
        record("finished")
        self.assertEqual(replay(rows, "expected"), 2)
        for bad in (rows[:-1], rows+rows, rows[:4]+rows[7:], rows[::-1]):
            with self.assertRaises(ValueError):
                replay(bad, "expected")
        with self.assertRaises(ValueError):
            replay(rows, "different")
        rows[6]["edges_ms"] = []
        with self.assertRaises(ValueError):
            replay(rows, "expected")

    def test_fixture_serial_protocol(self):
        tools = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for header in ("freertos/FreeRTOS.h", "freertos/task.h", "driver/gpio.h",
                           "driver/uart.h", "esp_err.h"):
                path = root/header
                path.parent.mkdir(exist_ok=True)
                path.touch()
            exe = root/"fixture.exe"
            subprocess.run(["gcc", "-std=c11", "-Wall", "-Werror", "-I", root,
                            tools/"host_fixture.c", "-o", exe], check=True, timeout=30)
            result = subprocess.run([exe], check=True, capture_output=True, text=True,
                                    input="ID?\nBASE?\nTRACE 2000\nTRACE 20000\nMETER 15000\n",
                                    timeout=5)
            self.assertEqual(result.stdout.splitlines(),
                             ["F411-RELAY-1", BASE, TRACE, "INVALID", "METER START", "METER END"])
