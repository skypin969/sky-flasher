"""Windows side of sky-flasher: the same steps as on Termux, with fastboot.exe and adb.exe from the PC,
a folder on the PC, and each ROM's flash_all.bat run by cmd. cli.py uses this module only on Windows.
The shared helpers in flash.py and sparse.py are imported as they are."""

import contextlib
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from sky_flasher.flash import (
    CRC_CHECK_ON,
    CRC_CHECK_VAR,
    IMAGES_FOLDER,
    SKIPPED_FOLDER,
    _getvar,
    _is_sparse_list,
)
from sky_flasher.sparse import Split, read_sparse_list
from sky_flasher.style import green, red

FLASH_SCRIPT = "flash_all.bat"
ROOT_CONFIG = Path.home() / ".sky-flasher" / "windows_root.txt"
# A flash line in a ROM .bat: fastboot %* flash <partition> %~dp0<file>
BAT_FLASH_LINE = re.compile(r"fastboot\s+%\*\s+flash\s+(\S+)\s+%~dp0([^\s|&]+)")
# Same job as SKIP_SHIM in flash.py: pass every call to the real fastboot, except flashing the
# partition named in SF_SKIP_PARTITIONS, which is skipped with success.
SKIP_SHIM = """@echo off
set "PREV="
set "SKIP="
:loop
if "%~1"=="" goto done
if /I "%PREV%"=="flash" if /I "%~1"=="%SF_SKIP_PARTITIONS%" set "SKIP=1"
set "PREV=%~1"
shift
goto loop
:done
if defined SKIP (
  echo sky-flasher: %SF_SKIP_PARTITIONS% skipped
  exit /B 0
)
"%SF_REAL_FASTBOOT%" %*
exit /B %ERRORLEVEL%
"""


def ensure_deps():
    """Nothing to install here: fastboot.exe and adb.exe come from the platform-tools folder."""
    return None


def ensure_shared_storage():
    """The folder on this PC that holds the ROMs and the files to share. The first choice is saved in ROOT_CONFIG."""
    if ROOT_CONFIG.exists():
        saved = Path(ROOT_CONFIG.read_text(encoding="utf-8").strip())
        if saved.is_dir():
            return saved

    downloads = Path.home() / "Downloads"
    print("Windows detected.")
    print("Choose the folder for ROMs and files:\n")
    print(f" 1 {downloads}")
    print(" 2 Other folder\n")
    while True:
        choice = input("Choice: ").strip()
        if choice == "1":
            chosen = downloads
        elif choice == "2":
            chosen = Path(input("\nFolder path: ").strip().strip('"'))
        else:
            print("\n" + red("Invalid choice!"))
            continue
        if chosen.is_dir():
            break
        print("\n" + red(f"✗ '{chosen}' is not a folder") + "\n")

    ROOT_CONFIG.parent.mkdir(parents=True, exist_ok=True)
    ROOT_CONFIG.write_text(str(chosen), encoding="utf-8")
    return chosen


def _find_tool(name):
    path = shutil.which(name)
    if path is None:
        print("\n" + red(f"✗ {name}.exe not found."))
        print("  Install Android platform-tools and add its folder to PATH.")
        print("  Then run sky-flasher again.\n")
        raise SystemExit(1)
    return path


def setup_fastboot():
    return _find_tool("fastboot")


def setup_adb():
    return _find_tool("adb")


def _is_rom_folder(path):
    try:
        entries = set(os.listdir(path))
    except OSError:
        return False
    return IMAGES_FOLDER in entries and FLASH_SCRIPT in entries


def find_roms(root):
    # Same walk as flash.find_roms, looking for flash_all.bat instead of flash_all.sh.
    results = []
    for current, dirs, _files in os.walk(root):
        remaining = []
        for name in dirs:
            if name == SKIPPED_FOLDER:
                continue
            full = Path(current) / name
            if _is_rom_folder(full):
                results.append(full)
            else:
                remaining.append(name)
        dirs[:] = remaining
    return results


def _bat_flashes(script_path):
    """(partition, path) for each flash line of the ROM's flash_all.bat, in script order. Paths use / separators."""
    flashes = []
    for line in Path(script_path).read_text(errors="replace").splitlines():
        lowered = line.strip().lower()
        if lowered.startswith("::") or lowered.startswith("rem "):
            continue
        for part, rel in BAT_FLASH_LINE.findall(line):
            flashes.append((part, rel.replace("\\", "/")))
    return flashes


def _plan_flash(rom_dir, script_path, fastboot_path):
    """Same rules as flash._plan_flash, read from flash_all.bat. Returns None to run the script unchanged,
    or (list_part, mismatches) when some partitions need the device's own split."""
    if _getvar(fastboot_path, CRC_CHECK_VAR) != CRC_CHECK_ON:
        return None
    flashes = _bat_flashes(script_path)
    list_flashes = [(part, rel) for part, rel in flashes if _is_sparse_list(rom_dir / rel)]
    if not list_flashes:
        raise ValueError("the device checks the sparse CRC, but flash_all.bat names no CRC list it can read")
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
    """Yields (folder, env) for one flash run: the folder holds a fastboot.bat stand-in that skips the given
    partition. The folder is removed afterwards."""
    real = shutil.which(fastboot_path) or fastboot_path
    folder = tempfile.mkdtemp(prefix="sky-flasher-")
    try:
        shim = os.path.join(folder, "fastboot.bat")
        with open(shim, "w", newline="\r\n") as f:
            f.write(SKIP_SHIM)
        yield folder, {"SF_REAL_FASTBOOT": real, "SF_SKIP_PARTITIONS": partition}
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def run_flash_script(script_path, fastboot_path, check_crc=True):
    """Runs the ROM's flash_all.bat with cmd, in the ROM folder. The CRC check and the messages are the same
    as for flash_all.sh on Termux."""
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
        result = subprocess.run(["cmd", "/c", str(script_path)], cwd=str(script_path.parent), env=env)
    else:
        list_part, mismatches = skipped
        width = max(len(name) for name, _rom_count, _device_count in mismatches)
        print("CRC check skipped: part count differs")
        for name, rom_count, device_count in mismatches:
            print(f"  {name:<{width}}  ROM {rom_count}, device {device_count}")
        print("Flashing uses this device's own split.\n")
        with _skipping_fastboot(fastboot_path, list_part) as (folder, shim_env):
            env = {**env, **shim_env, "PATH": folder + os.pathsep + env["PATH"]}
            result = subprocess.run(["cmd", "/c", str(script_path)], cwd=str(script_path.parent), env=env)

    if result.returncode != 0:
        print("\n" + red(f"✗ Flashing failed (exit code {result.returncode})") + "\n")
        raise SystemExit(result.returncode)

    print("\n" + green("Flashing complete") + "\n")
