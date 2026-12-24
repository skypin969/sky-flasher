import itertools
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from sky_flasher.sparse import Split, format_sparse_list, read_sparse_list

FLASH_SCRIPT = "flash_all.sh"
IMAGES_FOLDER = "images"
SKIPPED_FOLDER = "Android"
DOWNLOAD_FOLDER = "Download"
IMAGE_EXTENSION = ".img"
SPARSE_CRC_LIST = "sparsecrclist.txt"
CRC_CHECK_ON = "1"
MIB = 1 << 20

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


def _plan_crc_list(rom_dir, fastboot_path):
    """Checks the ROM's sparse CRC list against how this device splits each image.

    Returns None when the list already fits the device, or when the script would not
    use the list. Otherwise returns (max_download, rows, mismatches): rows is the rebuilt
    list as (name, [crc, ...]) and mismatches is [(name, device_parts, rom_parts), ...].
    """
    images_dir = rom_dir / IMAGES_FOLDER
    list_path = images_dir / SPARSE_CRC_LIST
    if _getvar(fastboot_path, "crc") != CRC_CHECK_ON or not list_path.is_file():
        return None
    value = _getvar(fastboot_path, "max-download-size")
    if value is None:
        return None
    max_download = int(value, 0)

    entries = []
    mismatches = []
    for name, (rom_count, rom_crcs) in read_sparse_list(list_path.read_text()).items():
        image = images_dir / (name + IMAGE_EXTENSION)
        if not image.is_file():
            entries.append((name, None, rom_crcs))
            continue
        split = Split(image, max_download)
        if split.count() != rom_count:
            mismatches.append((name, split.count(), rom_count))
        entries.append((name, split, rom_crcs))

    if not mismatches:
        return None

    # A whole image keeps the ROM's CRC, as fastboot sends it unchanged.
    rows = [
        (name, rom_crcs if split is None or split.whole else split.crcs())
        for name, split, rom_crcs in entries
    ]
    return max_download, rows, mismatches


@contextmanager
def _script_with_rebuilt_list(rom_dir, script_path, rows):
    """Yields a copy of the flash script that reads the rebuilt CRC list.

    The copy runs in a temporary folder whose images/ folder links to the ROM's images,
    with the rebuilt sparsecrclist.txt in place of the ROM's. The script itself is unchanged.
    """
    tmp = Path(tempfile.mkdtemp(prefix="sky-flasher-crc-"))
    try:
        tmp_images = tmp / IMAGES_FOLDER
        tmp_images.mkdir()
        for source in (rom_dir / IMAGES_FOLDER).iterdir():
            if source.name != SPARSE_CRC_LIST:
                os.symlink(source.resolve(), tmp_images / source.name)
        (tmp_images / SPARSE_CRC_LIST).write_text(format_sparse_list(rows))

        script_copy = tmp / script_path.name
        shutil.copyfile(script_path, script_copy)
        yield script_copy
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _print_rebuilt_list(max_download, mismatches):
    print(f"CRC list rebuilt for device limit {max_download / MIB:g} MiB")
    for name, device_parts, rom_parts in mismatches:
        print(f"  {name}: {device_parts} parts (ROM list: {rom_parts})")
    print("Flash continues with the rebuilt CRC list.\n")


def run_flash_script(script_path, fastboot_path):
    script_path = Path(script_path).resolve()
    env = {**os.environ, "PATH": os.path.dirname(fastboot_path) + os.pathsep + os.environ.get("PATH", "")}

    print("\nFlashing process will start now...\n")

    # Bagian baru: hanya jalan jika device memakai CRC list dan jumlah part tidak cocok.
    # Checked before anything is written, so a planning error stops the flash safely.
    try:
        plan = _plan_crc_list(script_path.parent, fastboot_path)
    except Exception as e:
        print(f"✗ Could not check the sparse CRC list: {e}\n")
        raise SystemExit(1)

    if plan is None:
        result = subprocess.run(["bash", str(script_path)], cwd=str(script_path.parent), env=env)
    else:
        max_download, rows, mismatches = plan
        _print_rebuilt_list(max_download, mismatches)
        with _script_with_rebuilt_list(script_path.parent, script_path, rows) as script_copy:
            result = subprocess.run(["bash", str(script_copy)], cwd=str(script_path.parent), env=env)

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
