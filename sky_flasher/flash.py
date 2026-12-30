import contextlib
import itertools
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from sky_flasher.sparse import LIST_HEADER, Split, read_sparse_list
from sky_flasher.style import BOLD_RED, BOLD_WHITE, RESET, dim_yellow, green, red

FLASH_SCRIPT = "flash_all.sh"
IMAGES_FOLDER = "images"
SKIPPED_FOLDER = "Android"
DOWNLOAD_FOLDER = "Download"
IMAGE_EXTENSION = ".img"
# A flash line in a ROM script: fastboot $* flash <partition> `dirname $0`/<file>
FLASH_LINE = re.compile(r"flash\s+(\S+)\s+(?:`dirname\s+\"?\$0\"?`|\$\(dirname\s+\"?\$0\"?\))/([^\s;&|\"']+)")
CRC_CHECK_VAR = "crc"  # fastboot variable: "1" means the device checks parts against a CRC list
CRC_CHECK_ON = "1"
# Fastboot stand-in for one flash run. It passes every call to the real fastboot, except
# flashing the partition named in SF_SKIP_PARTITIONS, which it skips with success.
SKIP_SHIM = """#!/bin/bash
prev=""
for arg in "$@"; do
  if [ "$prev" = "flash" ]; then
    for skip in $SF_SKIP_PARTITIONS; do
      if [ "$arg" = "$skip" ]; then
        echo "sky-flasher: $skip skipped"
        exit 0
      fi
    done
  fi
  prev="$arg"
done
exec "$SF_REAL_FASTBOOT" "$@"
"""

REBOOT_TIMEOUT = 15  # seconds to wait for 'fastboot reboot' before checking whether the device is still listed
SPINNER_FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
SPINNER_INTERVAL = 0.08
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
        self.color = BOLD_WHITE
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
            sys.stdout.write(f"{CLEAR_LINE}{dim_yellow(next(frames))} {self.color}{self.text}{RESET}")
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
                print("\n" + red(f"✗ fastboot not found at '{fastboot_path}'") + "\n")
                raise SystemExit(1)
            except subprocess.TimeoutExpired:
                time.sleep(0.4)
                continue

            output = (result.stdout + result.stderr).lower()

            if "no permissions" in output:
                status.set("no permission — check udev rules / device authorization", BOLD_RED)
            elif result.stdout.strip():
                status.stop()
                print("\n" + green("device connected") + "\n")
                return
            else:
                status.set("device not connected...", BOLD_WHITE)

            time.sleep(0.5)
    finally:
        status.stop()


def _getvar(fastboot_path, name):
    """Value of one fastboot variable, or None when the device does not report it."""
    result = subprocess.run([fastboot_path, "getvar", name], capture_output=True, text=True)
    for line in (result.stdout + result.stderr).splitlines():
        key, sep, value = line.partition(":")
        if sep and key.strip() == name:
            return value.strip()
    return None


def _script_flashes(script_path):
    """(partition, path) for each flash line of the ROM script, in script order."""
    return FLASH_LINE.findall(Path(script_path).read_text(errors="replace"))


def _is_sparse_list(path):
    try:
        with open(path, "rb") as f:
            return f.read(len(LIST_HEADER)) == LIST_HEADER.encode()
    except OSError:
        return False


def _plan_flash(rom_dir, script_path, fastboot_path):
    """Returns None to run the script unchanged. Otherwise returns (list_part, mismatches), where
    mismatches lists (partition, rom_count, device_count) for each partition whose part count
    differs from the ROM's list: the list is then not sent and the device's own split is used.

    Everything comes from the ROM script (which file is the list, which file goes to which
    partition), the list itself and the device (max-download-size).
    Raises ValueError when the list cannot be read or the device does not report what is needed.
    """
    if _getvar(fastboot_path, CRC_CHECK_VAR) != CRC_CHECK_ON:
        return None
    flashes = _script_flashes(script_path)
    list_flashes = [(part, rel) for part, rel in flashes if _is_sparse_list(rom_dir / rel)]
    if not list_flashes:
        raise ValueError("the device checks the sparse CRC, but flash_all.sh names no CRC list it can read")
    list_part, list_rel = list_flashes[0]
    value = _getvar(fastboot_path, "max-download-size")
    if value is None:
        raise ValueError("the device does not report max-download-size")
    max_download = int(value, 0)

    image_of = {}
    for part, rel in flashes:
        image_of.setdefault(part, rel)
    wanted = []
    for name, (rom_count, _rom_crcs) in read_sparse_list((rom_dir / list_rel).read_text()).items():
        rel = image_of.get(name)
        if rel is None or not (rom_dir / rel).is_file():
            continue
        wanted.append((name, rom_dir / rel, rom_count))
    if not wanted:
        raise ValueError("the script's CRC list names no image it flashes")

    mismatches = []
    for name, path, rom_count in wanted:
        device_count = Split(path, max_download).count()
        if device_count != rom_count:
            mismatches.append((name, rom_count, device_count))
    if not mismatches:
        return None
    return list_part, mismatches


@contextlib.contextmanager
def _skipping_fastboot(fastboot_path, partition):
    """Yields (folder, env) for one flash run: the folder holds a fastboot stand-in
    that skips flashing the given partition. The folder is removed afterwards."""
    real = shutil.which(fastboot_path) or fastboot_path
    folder = tempfile.mkdtemp(prefix="sky-flasher-")
    try:
        shim = os.path.join(folder, "fastboot")
        with open(shim, "w") as f:
            f.write(SKIP_SHIM)
        os.chmod(shim, 0o755)
        yield folder, {"SF_REAL_FASTBOOT": real, "SF_SKIP_PARTITIONS": partition}
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def run_flash_script(script_path, fastboot_path, check_crc=True):
    """Runs the ROM's flash_all.sh with bash, in the ROM folder. With check_crc, the CRC list is
    checked first and the device's own split is used when part counts differ. Without it, the script runs unchanged."""
    script_path = Path(script_path).resolve()
    env = {**os.environ, "PATH": os.path.dirname(fastboot_path) + os.pathsep + os.environ.get("PATH", "")}

    print("\nFlashing process will start now...\n")

    skipped = None
    if check_crc:
        # Checked before anything is written, so a planning error stops the flash safely.
        try:
            skipped = _plan_flash(script_path.parent, script_path, fastboot_path)
        except Exception as e:
            print(red(f"✗ Could not match the device split to the ROM's CRC list: {e}") + "\n")
            raise SystemExit(1)

    if skipped is None:
        result = subprocess.run(["bash", str(script_path)], cwd=str(script_path.parent), env=env)
    else:
        list_part, mismatches = skipped
        width = max(len(name) for name, _rom_count, _device_count in mismatches)
        print("CRC check skipped: part count differs")
        for name, rom_count, device_count in mismatches:
            print(f"  {name:<{width}}  ROM {rom_count}, device {device_count}")
        print("Flashing uses this device's own split.\n")
        with _skipping_fastboot(fastboot_path, list_part) as (folder, shim_env):
            env = {**env, **shim_env, "PATH": folder + os.pathsep + env["PATH"]}
            result = subprocess.run(["bash", str(script_path)], cwd=str(script_path.parent), env=env)

    if result.returncode != 0:
        print("\n" + red(f"✗ Flashing failed (exit code {result.returncode})") + "\n")
        raise SystemExit(result.returncode)

    print("\n" + green("Flashing complete") + "\n")


def find_images(root):
    """Paths relative to root (POSIX style) of every .img directly in root or in one folder below it,
    sorted by path. The Android folder directly under root is not searched, and deeper folders are not searched."""
    root = Path(root)
    try:
        folders = [root] + sorted(p for p in root.iterdir() if p.is_dir() and p.name != SKIPPED_FOLDER)
    except OSError:
        return []
    results = []
    for folder in folders:
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            if name.lower().endswith(IMAGE_EXTENSION) and (folder / name).is_file():
                results.append((folder / name).relative_to(root).as_posix())
    return sorted(results, key=str.lower)


def run_fastboot_flash(fastboot_path, partition, image_path):
    result = subprocess.run([fastboot_path, "flash", partition, str(image_path)])

    if result.returncode != 0:
        print("\n" + red(f"✗ Flashing failed (exit code {result.returncode})") + "\n")
        raise SystemExit(result.returncode)

    print("\n" + green("Flashing complete") + "\n")


def _fastboot_device_listed(fastboot_path):
    """True while 'fastboot devices' still lists a device. A timeout counts as not listed."""
    try:
        result = subprocess.run([fastboot_path, "devices"], capture_output=True, text=True, timeout=5)
    except subprocess.TimeoutExpired:
        return False
    return bool(result.stdout.strip())


def run_fastboot_reboot(fastboot_path):
    """Runs 'fastboot reboot' and shows its real output. Returns True once the device has left fastboot.

    fastboot can keep waiting after the device has already rebooted. If it is still running after
    REBOOT_TIMEOUT seconds and no device is listed in fastboot any more, the reboot counts as done.
    """
    print("\nRebooting device...\n")
    process = subprocess.Popen([fastboot_path, "reboot"])
    try:
        returncode = process.wait(timeout=REBOOT_TIMEOUT)
    except subprocess.TimeoutExpired:
        still_listed = _fastboot_device_listed(fastboot_path)
        process.kill()
        process.wait()
        if still_listed:
            print("\n" + red("✗ Device still in fastboot mode") + "\n")
            return False
        returncode = 0

    if returncode != 0:
        return False

    print("\n" + green("Device rebooted") + "\n")
    return True


def run_fastboot_set_active(fastboot_path, slot):
    """Runs 'fastboot set_active <slot>' and shows its real output. Returns True when fastboot succeeded."""
    result = subprocess.run([fastboot_path, "set_active", slot])
    if result.returncode != 0:
        print("\n" + red(f"✗ Set active slot failed (exit code {result.returncode})") + "\n")
        return False

    print("\n" + green(f"Active slot set to {slot}") + "\n")
    return True


def run_fastboot_check_slot(fastboot_path):
    """Runs 'fastboot getvar current-slot' and shows its real output. Nothing on the device is changed.
    Returns True when fastboot succeeded."""
    print()
    result = subprocess.run([fastboot_path, "getvar", "current-slot"])
    if result.returncode != 0:
        print("\n" + red(f"✗ Check slot failed (exit code {result.returncode})") + "\n")
        return False

    print()
    return True


def run_fastboot_reboot_bootloader(fastboot_path):
    """Runs 'fastboot reboot bootloader' and shows its real output. Returns True once the device is listed in fastboot again.

    The device leaves fastboot and comes back in it, so this waits for it to leave first, then for it to be listed again.
    """
    print("\nRebooting to bootloader...\n")
    result = subprocess.run([fastboot_path, "reboot", "bootloader"])
    if result.returncode != 0:
        print("\n" + red(f"✗ Reboot to bootloader failed (exit code {result.returncode})") + "\n")
        return False

    deadline = time.monotonic() + REBOOT_TIMEOUT
    while _fastboot_device_listed(fastboot_path):
        if time.monotonic() > deadline:
            print("\n" + red("✗ Device still in fastboot mode") + "\n")
            return False
        time.sleep(0.5)

    wait_for_device(fastboot_path)
    return True
