import os
import re
import subprocess
import time
from pathlib import Path

from sky_flasher.flash import SKIPPED_FOLDER, _WaitStatus
from sky_flasher.style import BOLD_WHITE, green, red

ZIP_EXTENSION = ".zip"
SIDELOAD_STATE = "sideload"  # state shown by 'adb devices' while the device is in sideload mode
RECOVERY_STATE = "recovery"  # state shown while the device is in recovery, before sideload is chosen
POLL_INTERVAL = 0.5
PERCENT_PATTERN = re.compile(rb"\(~(\d+)%\)")  # adb's '(~43%)' progress part, one 'Send' line per new value
PARTIAL_PERCENT_AT_END = re.compile(rb"\((?:~\d*%?)?\Z")  # '(~4' at the end, may still become '(~43%)'


def find_zips(root):
    """Paths of every .zip under root, relative to root (POSIX style), sorted by path.
    Subfolders are searched. The Android folder directly under root is not searched."""
    root = Path(root)
    results = []
    for current, dirs, files in os.walk(root):
        if Path(current) == root and SKIPPED_FOLDER in dirs:
            dirs.remove(SKIPPED_FOLDER)
        for name in files:
            if name.lower().endswith(ZIP_EXTENSION):
                results.append((Path(current) / name).relative_to(root).as_posix())
    return sorted(results, key=str.lower)


def wait_for_sideload(adb_path):
    """Returns once one device is listed in sideload state. Shows a spinner while waiting."""
    status = _WaitStatus()
    status.start()
    try:
        while True:
            try:
                result = subprocess.run([adb_path, "devices"], capture_output=True, text=True, timeout=5)
            except subprocess.TimeoutExpired:
                time.sleep(POLL_INTERVAL)
                continue

            states = [parts[1] for parts in (line.split() for line in result.stdout.splitlines()) if len(parts) == 2]
            if SIDELOAD_STATE in states:
                status.stop()
                print("\n" + green("device connected (sideload)") + "\n")
                return
            if RECOVERY_STATE in states:
                status.set("waiting for sideload...", BOLD_WHITE)
            else:
                status.set("device not connected...", BOLD_WHITE)
            time.sleep(POLL_INTERVAL)
    finally:
        status.stop()


def _copy_send_lines(source, zip_name):
    """Reads adb's output as it arrives and prints 'Send : name [N]' for each new progress value.
    N counts the Send lines printed, starting at 1. The rest of adb's output is not shown.
    Only a partial '(~4' at the end of what has arrived is held back, until the rest comes."""
    pending = b""
    last_percent = None
    count = 0
    while True:
        chunk = source.read1(4096)
        if not chunk:
            break
        data = pending + chunk
        match = PARTIAL_PERCENT_AT_END.search(data)
        cut = match.start() if match else len(data)
        for percent in PERCENT_PATTERN.finditer(data[:cut]):
            value = int(percent.group(1))
            if value != last_percent:
                last_percent = value
                count += 1
                print(f"Send : {zip_name} [{count}]", flush=True)
        pending = data[cut:]


def run_adb_sideload(adb_path, zip_path):
    """Runs 'adb sideload' and shows one 'Send : name [N]' line per progress value. Returns True when adb succeeded."""
    process = subprocess.Popen(
        [adb_path, "sideload", str(zip_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    _copy_send_lines(process.stdout, Path(zip_path).name)
    process.stdout.close()
    returncode = process.wait()

    if returncode != 0:
        print("\n" + red(f"✗ Sideload failed (exit code {returncode})") + "\n")
        return False

    print("\n" + green("Sideload finished") + "\n")
    return True
