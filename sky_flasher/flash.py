import os
import subprocess
import time
from pathlib import Path

FLASH_SCRIPT = "flash_all.sh"
IMAGES_FOLDER = "images"
SKIPPED_FOLDER = "Android"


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


def wait_for_device(fastboot_path):
    state = None
    while True:
        try:
            result = subprocess.run([fastboot_path, "devices"], capture_output=True, text=True, timeout=5)
        except FileNotFoundError:
            print(f"\n✗ fastboot not found at '{fastboot_path}'\n")
            raise SystemExit(1)
        except subprocess.TimeoutExpired:
            time.sleep(0.4)
            continue

        output = (result.stdout + result.stderr).lower()

        if "no permissions" in output:
            if state != "permission":
                print("no permission — check udev rules / device authorization")
                state = "permission"
        elif result.stdout.strip():
            print("\ndevice connected\n")
            return
        elif state != "waiting":
            print("device not connected...")
            state = "waiting"

        time.sleep(0.5)


def run_flash_script(script_path, fastboot_path):
    script_path = Path(script_path).resolve()
    env = {**os.environ, "PATH": os.path.dirname(fastboot_path) + os.pathsep + os.environ.get("PATH", "")}

    print("\nFlashing process will start now...\n")

    result = subprocess.run(["bash", str(script_path)], cwd=str(script_path.parent), env=env)

    if result.returncode != 0:
        print(f"\n✗ Flashing failed (exit code {result.returncode})\n")
        raise SystemExit(result.returncode)

    print("\nFlashing complete\n")
