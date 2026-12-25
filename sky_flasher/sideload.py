import os
import re
import subprocess
import sys
import time
from pathlib import Path

from sky_flasher.flash import SKIPPED_FOLDER, _WaitStatus
from sky_flasher.style import BOLD_WHITE, green, red

ZIP_EXTENSION = ".zip"
SIDELOAD_STATE = "sideload"  # state shown by 'adb devices' while the device is in sideload mode
RECOVERY_STATE = "recovery"  # state shown while the device is in recovery, before sideload is chosen
POLL_INTERVAL = 0.5
PERCENT_PATTERN = re.compile(rb"[ \t]*\(~\d+%\)")  # the '(~43%)' part of adb's progress line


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


def _without_percent(data):
    return PERCENT_PATTERN.sub(b"", data).decode("utf-8", errors="replace")


def _copy_without_percent(source, target):
    """Copies adb's output to target as it arrives, leaving out the '(~N%)' part.
    adb ends each progress update with a carriage return, so each update is copied when it ends."""
    pending = b""
    while True:
        chunk = source.read1(4096)
        if not chunk:
            break
        *pieces, pending = re.split(rb"(?<=[\r\n])", pending + chunk)
        for piece in pieces:
            target.write(_without_percent(piece))
        target.flush()
    if pending:
        target.write(_without_percent(pending))
        target.flush()


def run_adb_sideload(adb_path, zip_path):
    """Runs 'adb sideload' and shows its output without the '(~N%)' part. Returns True when adb succeeded."""
    process = subprocess.Popen(
        [adb_path, "sideload", str(zip_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    _copy_without_percent(process.stdout, sys.stdout)
    process.stdout.close()
    returncode = process.wait()

    if returncode != 0:
        print("\n" + red(f"✗ Sideload failed (exit code {returncode})") + "\n")
        return False

    print("\nSideload finished\n")
    return True
