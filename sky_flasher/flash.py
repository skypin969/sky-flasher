import itertools
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

FLASH_SCRIPT = "flash_all.sh"
IMAGES_FOLDER = "images"
SKIPPED_FOLDER = "Android"
DOWNLOAD_FOLDER = "Download"
IMAGE_EXTENSION = ".img"

SPINNER_FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
SPINNER_INTERVAL = 0.08
WHITE = "\033[37m"
RED = "\033[31m"
RESET = "\033[0m"
CLEAR_LINE = "\r\033[K"


def is_flashable_dir(path):
    try:
        entries = set(os.listdir(path))
    except OSError:
        return False
    return IMAGES_FOLDER in entries and FLASH_SCRIPT in entries


def find_roms(root):
    # Same walk order as MiTool: ROM folders of a folder are listed before
    # its subfolders are searched. Extracted folders only, no .tgz archives.
    results = []
    for current, dirs, _files in os.walk(root):
        remaining = []
        for name in dirs:
            if name == SKIPPED_FOLDER:
                continue
            full = Path(current) / name
            if is_flashable_dir(full):
                results.append(full)
            else:
                remaining.append(name)
        dirs[:] = remaining
    return results


class _WaitStatus:
    """Spinner line shown while waiting for a device.

    Like MiTool, it only animates in a terminal. When output goes to a file
    or pipe, nothing is shown while waiting.
    """

    def __init__(self):
        self.text = "device not connected..."
        self.color = WHITE
        self._animate = sys.stdout.isatty()
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        if self._animate and self._thread is None:
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()

    def set(self, text, color):
        self.text = text
        self.color = color

    def stop(self):
        if self._thread is not None:
            self._stop.set()
            self._thread.join()
            self._thread = None
            sys.stdout.write(CLEAR_LINE)
            sys.stdout.flush()

    def _run(self):
        frames = itertools.cycle(SPINNER_FRAMES)
        while not self._stop.is_set():
            sys.stdout.write(f"{CLEAR_LINE}{self.color}{next(frames)} {self.text}{RESET}")
            sys.stdout.flush()
            self._stop.wait(SPINNER_INTERVAL)


def wait_for_device(fastboot_path):
    status = _WaitStatus()
    status.start()
    try:
        while True:
            try:
                result = subprocess.run([fastboot_path, "devices"], capture_output=True, text=True, timeout=5)
            except FileNotFoundError:
                status.stop()
                print(f"\n✗ fastboot not found at '{fastboot_path}'\n")
                raise SystemExit(1)
            except subprocess.TimeoutExpired:
                time.sleep(0.4)
                continue

            output = (result.stdout + result.stderr).lower()

            if "no permissions" in output:
                status.set("no permission — check udev rules / device authorization", RED)
            elif result.stdout.strip():
                status.stop()
                print("\ndevice connected\n")
                return
            else:
                status.set("device not connected...", WHITE)

            time.sleep(0.5)
    finally:
        status.stop()


def run_flash_script(script_path, fastboot_path):
    script_path = Path(script_path).resolve()
    env = {**os.environ, "PATH": os.path.dirname(fastboot_path) + os.pathsep + os.environ.get("PATH", "")}

    print("\nFlashing process will start now...\n")

    result = subprocess.run(["bash", str(script_path)], cwd=str(script_path.parent), env=env)

    if result.returncode != 0:
        print(f"\n✗ Flashing failed (exit code {result.returncode})\n")
        raise SystemExit(result.returncode)

    print("\nFlashing complete\n")


def find_images(download_dir):
    """Names of .img files directly inside download_dir (subfolders are not searched), sorted by name."""
    try:
        entries = os.listdir(download_dir)
    except OSError:
        return []
    names = [
        name
        for name in entries
        if name.lower().endswith(IMAGE_EXTENSION) and os.path.isfile(os.path.join(download_dir, name))
    ]
    return sorted(names, key=str.lower)


def run_fastboot_flash(fastboot_path, partition, image_path):
    result = subprocess.run([fastboot_path, "flash", partition, str(image_path)])

    if result.returncode != 0:
        print(f"\n✗ Flashing failed (exit code {result.returncode})\n")
        raise SystemExit(result.returncode)

    print("\nFlashing complete\n")


def run_fastboot_reboot(fastboot_path):
    """Runs 'fastboot reboot' and shows its real output. Returns True if it succeeded."""
    result = subprocess.run([fastboot_path, "reboot"])
    return result.returncode == 0
