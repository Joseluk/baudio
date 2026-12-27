"""Link the generated host API and check two blocks on one installed iPhone simulator."""

import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def simctl(*args, **kwargs):
    return subprocess.run(["xcrun", "simctl", *args], check=True, **kwargs)


def select_device():
    output = simctl("list", "devices", "available", "-j", capture_output=True)
    devices = json.loads(output.stdout)["devices"]
    for runtime in sorted(devices, reverse=True):
        if ".iOS-" not in runtime:
            continue
        for device in devices[runtime]:
            if device["name"].startswith("iPhone") and device["state"] in ("Booted", "Shutdown"):
                return device
    raise SystemExit("No available iPhone simulator. Install an iOS simulator runtime in Xcode.")


def main():
    directory = ROOT / "target" / "ios-sim"
    directory.mkdir(parents=True, exist_ok=True)
    archive = directory / "libbaudio.a"
    probe = directory / "impulses"
    subprocess.run([
        "blood", "build", "baudio.bridge", "--release", "--target", "ios-sim-arm64",
        "--emit", "staticlib", "--emit-header", directory / "baudio.h", "-o", archive,
    ], cwd=ROOT, check=True)
    sdk = subprocess.check_output(
        ["xcrun", "--sdk", "iphonesimulator", "--show-sdk-path"], text=True
    ).strip()
    subprocess.run([
        "xcrun", "--sdk", "iphonesimulator", "clang", "-target", "arm64-apple-ios17.4-simulator",
        "-isysroot", sdk, "-std=c11", "-O2", "-I", directory, ROOT / "tools" / "host" / "impulses.c",
        archive, "-o", probe,
    ], check=True)
    device = select_device()
    udid = device["udid"]
    print(f"Testing baudio with {device['name']}", flush=True)
    started = False
    try:
        if device["state"] == "Shutdown":
            simctl("boot", udid)
            started = True
        simctl("bootstatus", udid, timeout=300)
        result = simctl("spawn", udid, probe, timeout=60, stdout=subprocess.PIPE, text=True)
        print(result.stdout, end="")
        if "PASS baudio host:" not in result.stdout:
            raise SystemExit("No success marker from the simulator")
    finally:
        if started:
            simctl("shutdown", udid)


if __name__ == "__main__":
    main()
