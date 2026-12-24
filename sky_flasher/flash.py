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

from sky_flasher.sparse import LIST_HEADER, ImageParts, read_sparse_list

FLASH_SCRIPT = "flash_all.sh"
IMAGES_FOLDER = "images"
SKIPPED_FOLDER = "Android"
DOWNLOAD_FOLDER = "Download"
IMAGE_EXTENSION = ".img"
# A flash line in a ROM script: fastboot $* flash <partition> `dirname $0`/<file>
FLASH_LINE = re.compile(r"flash\s+(\S+)\s+(?:`dirname\s+\"?\$0\"?`|\$\(dirname\s+\"?\$0\"?\))/([^\s;&|\"']+)")
CRC_CHECK_VAR = "crc"  # fastboot variable: "1" means the device checks parts against a CRC list
CRC_CHECK_ON = "1"
MIB = 1 << 20
# Fastboot stand-in for one flash run. It passes every call to the real fastboot, except
# flashing the partitions named in SF_SKIP_PARTITIONS, which it skips with success.
SKIP_SHIM = """#!/bin/bash
prev=""
for arg in "$@"; do
  if [ "$prev" = "flash" ]; then
    for skip in $SF_SKIP_PARTITIONS; do
      if [ "$arg" = "$skip" ]; then
        echo "sky-flasher: skipped flashing $skip"
        exit 0
      fi
    done
  fi
  prev="$arg"
done
exec "$SF_REAL_FASTBOOT" "$@"
"""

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
    """Chooses how to flash so the device accepts the ROM's CRC list.

    Returns (limit, skipped):
      (None, [])          the script runs unchanged, because the device's own split already
                          gives the list's part counts
      (limit, [])         the script runs with -S limit, the split whose parts match the list
      (None, [partition]) no split up to the device limit matches the list, so the list is
                          not sent (partition is skipped) and the device's own split is used
    Everything comes from the ROM script (which file is the list, which file goes to which
    partition), the list itself and the device (max-download-size). Raises ValueError when
    the list cannot be read or the device does not report what is needed.
    """
    if _getvar(fastboot_path, CRC_CHECK_VAR) != CRC_CHECK_ON:
        return None, []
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
    for name, (rom_count, rom_crcs) in read_sparse_list((rom_dir / list_rel).read_text()).items():
        rel = image_of.get(name)
        if rel is None or not (rom_dir / rel).is_file():
            continue
        wanted.append((ImageParts(rom_dir / rel), rom_count, rom_crcs))
    if not wanted:
        raise ValueError("the script's CRC list names no image it flashes")

    def counts_match(limit):
        return all(image.count(limit) == rom_count for image, rom_count, _crcs in wanted)

    def crcs_match(limit, first_only):
        return all(image.crcs_match(limit, crcs, first_only) for image, _count, crcs in wanted)

    if counts_match(max_download):
        return None, []

    # A part holds at most `limit` bytes, so a split that gives rom_count parts sends at
    # least sparse_bytes / rom_count bytes per part. Whole MiB sizes below that cannot match.
    start = max(image.sparse_bytes() // max(rom_count, 1) for image, rom_count, _crcs in wanted) // MIB
    for mib in range(max(start, 1), max_download // MIB + 1):
        limit = mib * MIB
        # Equal part counts are not enough: the part boundaries must be the list's too.
        # The first part's CRC shows that quickly; the whole list is checked before flashing.
        if counts_match(limit) and crcs_match(limit, first_only=True) and crcs_match(limit, first_only=False):
            return limit, []
    return None, [list_part]


@contextlib.contextmanager
def _skipping_fastboot(fastboot_path, partitions):
    """Yields (folder, env) for one flash run: the folder holds a fastboot stand-in
    that skips flashing the given partitions. The folder is removed afterwards."""
    real = shutil.which(fastboot_path) or fastboot_path
    folder = tempfile.mkdtemp(prefix="sky-flasher-")
    try:
        shim = os.path.join(folder, "fastboot")
        with open(shim, "w") as f:
            f.write(SKIP_SHIM)
        os.chmod(shim, 0o755)
        yield folder, {"SF_REAL_FASTBOOT": real, "SF_SKIP_PARTITIONS": " ".join(partitions)}
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def run_flash_script(script_path, fastboot_path):
    script_path = Path(script_path).resolve()
    env = {**os.environ, "PATH": os.path.dirname(fastboot_path) + os.pathsep + os.environ.get("PATH", "")}

    print("\nFlashing process will start now...\n")

    # Checked before anything is written, so a planning error stops the flash safely.
    try:
        limit, skipped = _plan_flash(script_path.parent, script_path, fastboot_path)
    except Exception as e:
        print(f"✗ Could not match the device split to the ROM's CRC list: {e}\n")
        raise SystemExit(1)

    if skipped:
        print(
            f"No split up to this device's limit matches the ROM's CRC list for '{skipped[0]}'.\n"
            "The list is not sent; the device's own split is used.\n"
        )
        with _skipping_fastboot(fastboot_path, skipped) as (folder, shim_env):
            env = {**env, **shim_env, "PATH": folder + os.pathsep + env["PATH"]}
            result = subprocess.run(["bash", str(script_path)], cwd=str(script_path.parent), env=env)
    elif limit is None:
        result = subprocess.run(["bash", str(script_path)], cwd=str(script_path.parent), env=env)
    else:
        print(f"Splitting images at {limit / MIB:g} MiB to match the ROM's CRC list.\n")
        result = subprocess.run(
            ["bash", str(script_path), "-S", str(limit)], cwd=str(script_path.parent), env=env
        )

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
