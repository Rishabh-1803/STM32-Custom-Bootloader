"""Build the Blackpill release images from a clean checkout without CubeIDE."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
USB = "Middlewares/ST/STM32_USB_Device_Library"
HAL = "Drivers/STM32F4xx_HAL_Driver"
TARGETS = {"Bootloader": 0x08000000, "App_Blink": 0x08010000}
SLOT = 65536
SRAM = 131072
PACKAGE = 16384
OVERHEAD = 80


def check_image(name, image, ram):
    origin = TARGETS[name]
    if not 8 <= len(image) <= SLOT:
        raise ValueError(f"{name} must fit the 64 KiB slot and contain vectors")
    if name == "App_Blink" and len(image) + OVERHEAD > PACKAGE:
        raise ValueError("App_Blink exceeds the signed package limit")
    if not 0 < ram <= SRAM:
        raise ValueError(f"{name} RAM allocation outside SRAM")
    stack, reset = struct.unpack_from("<II", image)
    if stack != 0x20000000 + SRAM:
        raise ValueError(f"{name} unexpected initial stack pointer")
    if not reset & 1 or not origin + 8 <= (reset & ~1) < origin + len(image):
        raise ValueError(f"{name} invalid Thumb reset vector")
    return {"flash_bytes": len(image), "slot_free_bytes": SLOT - len(image),
            "ram_allocated_bytes": ram, "ram_unallocated_bytes": SRAM - ram,
            "sha256": hashlib.sha256(image).hexdigest()}


def build(name, out, prefix, key_dir=None, *, anchor_dir=None):
    project = ROOT / name
    dirs = ["Core/Src", HAL + "/Src"]
    includes = ["Core/Inc", HAL + "/Inc", HAL + "/Inc/Legacy",
                "Drivers/CMSIS/Device/ST/STM32F4xx/Include", "Drivers/CMSIS/Include"]
    if name == "Bootloader":
        dirs += ["USB_DEVICE/App", "USB_DEVICE/Target", USB + "/Core/Src", USB + "/Class/CDC/Src"]
        includes += ["USB_DEVICE/App", "USB_DEVICE/Target", USB + "/Core/Inc", USB + "/Class/CDC/Inc"]
    sources = [str(p.relative_to(project)) for d in dirs for p in sorted((project / d).glob("*.c"))]
    elf = out / (name + ".elf")
    binary = out / (name + ".bin")
    compiler = [
        prefix + "gcc", "-mcpu=cortex-m4", "-mthumb", "-mfpu=fpv4-sp-d16",
        "-mfloat-abi=hard", "-std=gnu11", "-Os", "-DUSE_HAL_DRIVER", "-DSTM32F411xE",
        "-ffunction-sections", "-fdata-sections", "-Wall", "--specs=nano.specs",
        "--specs=nosys.specs", "-static", *(["-I" + str(anchor_dir)] if anchor_dir else []),
        *("-I" + d for d in includes),
        *(["-DF411_ENCRYPTED_ONLY", "-I" + str(key_dir)] if key_dir else []),
    ]
    # The release workflow also uses this builder with tags predating the journal.
    if name == "Bootloader" and (project / "Core/Src/version_floor.c").is_file():
        # Compile the opt-in journal and caller for Cortex-M4. No storage driver
        # exists on the Blackpill, so keep these objects out of both images.
        with tempfile.TemporaryDirectory() as tmp:
            for unit in ("version_floor", "authenticated_boot"):
                subprocess.run([*compiler, "-DF411_VERSION_FLOOR", "-c", f"Core/Src/{unit}.c",
                                "-o", Path(tmp)/(unit + ".o")], cwd=project, check=True)
    subprocess.run([
        *compiler, *sources, "Core/Startup/startup_stm32f411ceux.s", "-T", "STM32F411CEUX_FLASH.ld",
        "-Wl,--gc-sections", "-Wl,-Map=" + str(out / (name + ".map")),
        "-Wl,--start-group", "-lc", "-lm", "-Wl,--end-group", "-o", elf],
        cwd=project, check=True)
    subprocess.run([prefix + "objcopy", "-O", "binary", elf, binary], check=True)
    sizes = subprocess.check_output([prefix + "size", "-B", elf], text=True)
    _, data, bss = map(int, sizes.splitlines()[-1].split()[:3])
    report = check_image(name, binary.read_bytes(), data + bss)
    if name == "App_Blink":
        report["signed_package_free_bytes"] = PACKAGE - OVERHEAD - report["flash_bytes"]
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--toolchain-bin", type=Path, help="Directory containing arm-none-eabi-gcc")
    parser.add_argument("--transport-key", type=Path, help="private development build only, embeds raw 32-byte key")
    args = parser.parse_args()
    prefix = "arm-none-eabi-"
    if args.toolchain_bin:
        prefix = str(args.toolchain_bin.resolve() / prefix)
    out = ROOT / ".build" / ("private-firmware" if args.transport_key else "firmware")
    out.mkdir(parents=True, exist_ok=True)
    report = out / "sizes.json"
    report.unlink(missing_ok=True)
    results = {"compiler": subprocess.check_output([prefix + "gcc", "--version"],
                                                  text=True).splitlines()[0]}
    with tempfile.TemporaryDirectory() as tmp:
        key_dir = None
        if args.transport_key:
            key = args.transport_key.read_bytes()
            if len(key) != 32:
                parser.error("Expected 32 random bytes")
            key_dir = Path(tmp)
            values = ",".join(map(str, key))
            (key_dir / "transport_key.h").write_text(
                "static const unsigned char transport_key[32] = {" + values + "};")
        for name in TARGETS:
            results[name] = build(name, out, prefix, key_dir if name == "Bootloader" else None)
    if args.transport_key:
        results["App_Blink"]["signed_package_free_bytes"] -= 108
        if results["App_Blink"]["signed_package_free_bytes"] < 0:
            raise ValueError("Application exceeds encrypted package limit")
    summary = json.dumps(results, indent=2)
    report.write_text(summary + "\n", encoding="utf-8")
    print(summary)


if __name__ == "__main__":
    main()
