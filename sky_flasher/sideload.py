import os
import subprocess
import time
from pathlib import Path

from sky_flasher.flash import SKIPPED_FOLDER
from sky_flasher.style import green, red

ZIP_EXTENSION = ".zip"
SIDELOAD_STATE = "sideload"  # state shown by 'adb devices' while the device is in sideload mode
POLL_INTERVAL = 0.5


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
    """Returns once one device is listed in sideload state."""
    while True:
        try:
            result = subprocess.run([adb_path, "devices"], capture_output=True, text=True, timeout=5)
        except subprocess.TimeoutExpired:
            time.sleep(POLL_INTERVAL)
            continue

        for line in result.stdout.splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[1] == SIDELOAD_STATE:
                print("\n" + green("device connected (sideload)") + "\n")
                return
        time.sleep(POLL_INTERVAL)


def run_adb_sideload(adb_path, zip_path):
    """Runs 'adb sideload' and shows its output as it is. Returns True when adb succeeded."""
    result = subprocess.run([adb_path, "sideload", str(zip_path)])

    if result.returncode != 0:
        print("\n" + red(f"✗ Sideload failed (exit code {result.returncode})") + "\n")
        return False

    print("\nSideload finished\n")
    return True
