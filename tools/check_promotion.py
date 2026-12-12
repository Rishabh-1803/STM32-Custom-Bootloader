"""Read back a promoted Blackpill package via ST-Link or audit a saved capture."""
import argparse
from datetime import datetime
from pathlib import Path
import shutil
import subprocess
import tempfile

from verify_recovery import PUBLIC_HEADER, load_key, verify_package, verify

CLI = "STM32_Programmer_CLI"
WINDOWS = Path(r"C:\Program Files\STMicroelectronics\STM32Cube\STM32CubeProgrammer\bin\STM32_Programmer_CLI.exe")


def check(data, key, *, capture=None, cli=None, output=None):
    version, payload = verify_package(data, key)
    if capture is None:
        program = cli or shutil.which(CLI) or WINDOWS
        folder = Path(output or ".build/readbacks").resolve()
        folder.mkdir(parents=True, exist_ok=True)
        capture = Path(tempfile.mkdtemp(prefix=datetime.now().strftime("%Y%m%d-%H%M%S-"), dir=folder))
        print(f"Saving readback to {capture}", flush=True)
        record = len(data) + 16
        for name, address, count in (("active", "0x08010000", len(payload)),
                                     ("backup", "0x08040000", record),
                                     ("candidate", "0x08060000", record),
                                     ("flags", "0x08065000", 8)):
            dest = capture / (name + ".bin")
            subprocess.run([str(program), "-c", "port=SWD", "mode=HOTPLUG",
                            "-u", address, str(count), str(dest)], check=True, timeout=45)
            if dest.stat().st_size != count:
                raise ValueError(f"Incomplete readback of {name}")
    result = verify(capture, "promotion", key)
    for slot in ("backup.bin", "candidate.bin"):
        if (capture / slot).read_bytes()[16:] != data:
            raise ValueError(f"{slot} does not contain the requested signed v{version} package")
    return result + " - exact package and health markers verified"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("--key-header", type=Path, default=PUBLIC_HEADER)
    parser.add_argument("--capture", type=Path, help="verify an existing directory without opening SWD")
    parser.add_argument("--cli", type=Path, help="path to STM32_Programmer_CLI")
    parser.add_argument("--output", type=Path, help="parent directory for new readbacks")
    args = parser.parse_args()
    if args.capture and (args.cli or args.output):
        parser.error("--capture cannot be combined with --cli or --output")
    try:
        print(check(args.package.read_bytes(), load_key(args.key_header), capture=args.capture,
                    cli=args.cli, output=args.output))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"FAIL {error}\n")
