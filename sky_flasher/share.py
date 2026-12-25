"""Send any file from shared storage to the phone with adb push, while Android is running."""

import subprocess
import time
from pathlib import Path

from sky_flasher.flash import DOWNLOAD_FOLDER, _WaitStatus
from sky_flasher.style import BOLD_WHITE, green, red

ANDROID_STATE = "device"  # state shown by 'adb devices' while Android runs with USB debugging allowed
REMOTE_FOLDER = "/sdcard/Download/"
POLL_INTERVAL = 0.5


def find_files(root):
    """Paths of the files directly in the Download folder under root, relative to root (POSIX style), sorted by name.
    Subfolders and the files inside them are not listed. Returns an empty list if Download does not exist."""
    root = Path(root)
    folder = root / DOWNLOAD_FOLDER
    if not folder.is_dir():
        return []
    results = [f.relative_to(root).as_posix() for f in folder.iterdir() if f.is_file()]
    return sorted(results, key=str.lower)


def wait_for_android(adb_path):
    """Returns once one device is listed in device state, meaning Android runs with USB debugging allowed.
    Shows a spinner while waiting."""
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
            if ANDROID_STATE in states:
                status.stop()
                print("\n" + green("device connected (adb)") + "\n")
                return
            status.set("device not connected...", BOLD_WHITE)
            time.sleep(POLL_INTERVAL)
    finally:
        status.stop()


def run_adb_push(adb_path, local_path):
    """Pushes one file to REMOTE_FOLDER and shows adb's output as it is. Returns True when adb succeeded.

    -Z turns off transfer compression, because photos, videos and apps are already compressed."""
    result = subprocess.run([adb_path, "push", "-Z", str(local_path), REMOTE_FOLDER])

    if result.returncode != 0:
        print("\n" + red(f"✗ Push failed (exit code {result.returncode})") + "\n")
        return False

    print("\n" + green("File sent") + "\n")
    return True
