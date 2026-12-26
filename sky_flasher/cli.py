import sys
from pathlib import Path

from sky_flasher.flash import (
    DOWNLOAD_FOLDER,
    find_images,
    run_fastboot_flash,
    run_fastboot_reboot,
    wait_for_device,
)
from sky_flasher.share import find_files, run_adb_push, wait_for_android
from sky_flasher.sideload import find_zips, run_adb_sideload, wait_for_sideload
from sky_flasher.style import dim_yellow, green, red

# Only the steps that differ between Termux and Windows are chosen here. Everything else is shared.
if sys.platform == "win32":
    from sky_flasher.windows import (
        FLASH_SCRIPT,
        ensure_deps,
        ensure_shared_storage,
        find_roms,
        run_flash_script,
        setup_adb,
        setup_fastboot,
    )
else:
    from sky_flasher.deps import ensure_deps
    from sky_flasher.flash import FLASH_SCRIPT, find_roms, run_flash_script
    from sky_flasher.termux import ensure_shared_storage, setup_adb, setup_fastboot


def folder_text(root, rel):
    """The folder that holds rel, shown under its name. A file or folder directly in root shows the root path."""
    folder = rel.rpartition("/")[0]
    return folder if folder else f"{root.resolve()}/"


def prompt_rom_choice(candidates, root):
    print()
    for i, path in enumerate(candidates, start=1):
        print(f" {i} {path.name}")
        print(dim_yellow(f"   {folder_text(root, path.relative_to(root).as_posix())}"))
    print()
    print(" 0 Back")

    while True:
        choice = input(f"\n Enter your {green('choice')} › ").strip()
        if choice == "0":
            return None
        if choice.isdigit() and 1 <= int(choice) <= len(candidates):
            return candidates[int(choice) - 1]
        print("\n" + red("Invalid choice!"))


def prompt_script_choice():
    print()
    print(f" 1 {FLASH_SCRIPT}")
    print()
    print(" 0 Back")

    while True:
        choice = input(f"\n Enter your {green('choice')} › ").strip()
        if choice == "0":
            return None
        if choice == "1":
            return FLASH_SCRIPT
        print("\n" + red("Invalid choice!"))


def flash_fastboot_rom():
    """Returns to the main menu after Back, and also after a flash attempt (success or failure)."""
    _flash_rom(check_crc=True)


def flash_rom_ports():
    """Same as flash_fastboot_rom, but the ROM script runs without the CRC check."""
    _flash_rom(check_crc=False)


def _flash_rom(check_crc):
    fastboot_path = setup_fastboot()

    root = ensure_shared_storage()
    if not root.exists():
        print("\n" + red(f"✗ '{root}' does not exist") + "\n")
        raise SystemExit(1)

    candidates = find_roms(root)
    if not candidates:
        print("\n" + red(f"No ROMs found under '{root}'"))
        print("\n Please download or transfer a ROM there.\n")
        raise SystemExit(1)

    while True:
        rom_dir = prompt_rom_choice(candidates, root)
        if rom_dir is None:
            return

        script = prompt_script_choice()
        if script is not None:
            break

    print("\nEnsure you're in Fastboot mode\n")
    try:
        wait_for_device(fastboot_path)
        run_flash_script(rom_dir / script, fastboot_path, check_crc=check_crc)
    except SystemExit:
        pass  # the failure message is already printed; go back to the main menu
    except Exception as e:
        print("\n" + red(f"✗ {e}") + "\n")


PARTITIONS = ["boot", "init_boot", "vendor_boot"]


def prompt_partition_choice():
    """Returns a partition name, or None for Back. An empty custom name shows this menu again."""
    while True:
        print()
        for i, name in enumerate(PARTITIONS, start=1):
            print(f" {i} {name}")
        print(" 4 Other partition")
        print()
        print(" 0 Back")

        choice = input(f"\n Enter your {green('choice')} › ").strip()
        if choice == "0":
            return None
        if choice in ("1", "2", "3"):
            return PARTITIONS[int(choice) - 1]
        if choice == "4":
            name = input("\nPartition name: ").strip()
            if name:
                return name
            continue
        print("\n" + red("Invalid choice!"))


def prompt_file_choice(entries):
    """entries are (name, value, folder) triples; the folder is shown in yellow under the name.
    Returns the chosen value, or None for Back."""
    print()
    for i, (name, _value, folder) in enumerate(entries, start=1):
        print(f" {i} {name}")
        print(dim_yellow(f"   {folder}"))
    print()
    print(" 0 Back")

    while True:
        choice = input(f"\n Enter your {green('choice')} › ").strip()
        if choice == "0":
            return None
        if choice.isdigit() and 1 <= int(choice) <= len(entries):
            return entries[int(choice) - 1][1]
        print("\n" + red("Invalid choice!"))


def prompt_after_flash_choice():
    """Shown after a flash attempt, on success or failure. Returns '1', '2' or '0'."""
    print()
    print(" 1 Flash another file\n")
    print(" 2 Reboot device\n")
    print(" 0 Back")

    while True:
        choice = input(f"\n Enter your {green('choice')} › ").strip()
        if choice in ("1", "2", "0"):
            return choice
        print("\n" + red("Invalid choice!"))


def flash_file_img():
    """Returns to the main menu after Back, after a successful Reboot device, or after an unexpected error.

    Flash another file returns to the partition menu. A failed flash or a failed reboot shows the post-flash menu again.
    """
    fastboot_path = setup_fastboot()

    root = ensure_shared_storage()
    names = find_images(root)
    if not names:
        print("\n" + red(f"No .img files found in '{root}'"))
        print("\n Please download or transfer an image there.\n")
        return

    entries = [(Path(rel).name, rel, folder_text(root, rel)) for rel in names]
    while True:
        partition = prompt_partition_choice()
        if partition is None:
            return

        image = prompt_file_choice(entries)
        if image is None:
            continue

        print("\nEnsure you're in Fastboot mode\n")
        try:
            wait_for_device(fastboot_path)
        except SystemExit:
            return
        except Exception as e:
            print("\n" + red(f"✗ {e}") + "\n")
            return

        try:
            run_fastboot_flash(fastboot_path, partition, root / image)
        except SystemExit:
            pass  # the failure message is already printed; show the post-flash menu below
        except Exception as e:
            print("\n" + red(f"✗ {e}") + "\n")
            return

        while True:
            choice = prompt_after_flash_choice()
            if choice == "1":
                break  # back to the partition menu
            if choice == "0":
                return
            try:
                rebooted = run_fastboot_reboot(fastboot_path)
            except Exception as e:
                print("\n" + red(f"✗ {e}") + "\n")
                return
            if rebooted:
                return


def adb_sideload():
    """Returns to the main menu after Back. After each sideload, the zip list is shown again.

    A failed sideload shows the error and the zip list again.
    """
    adb_path = setup_adb()

    root = ensure_shared_storage()
    while True:
        names = find_zips(root)
        if not names:
            print("\n" + red(f"No .zip files found under '{root}'"))
            print("\n Please download or transfer a zip there.\n")
            return

        path = prompt_file_choice([(Path(rel).name, rel, folder_text(root, rel)) for rel in names])
        if path is None:
            return

        print("\nPut the device in recovery, choose ADB sideload, then wait...\n")
        try:
            wait_for_sideload(adb_path)
            run_adb_sideload(adb_path, root / path)
        except Exception as e:
            print("\n" + red(f"✗ {e}") + "\n")
            return


def share_files():
    """Lists only the files directly in the Download folder. Returns to the main menu after Back.
    After each file is sent, the file list is shown again.

    The phone must be running Android with USB debugging allowed. A failed push shows the file list again.
    """
    adb_path = setup_adb()

    root = ensure_shared_storage()
    while True:
        names = find_files(root)
        if not names:
            print("\n" + red(f"No files found under '{root / DOWNLOAD_FOLDER}'"))
            print("\n Please download or transfer a file there.\n")
            return

        path = prompt_file_choice([(Path(rel).name, rel, folder_text(root, rel)) for rel in names])
        if path is None:
            return

        try:
            wait_for_android(adb_path)
            run_adb_push(adb_path, root / path)
        except Exception as e:
            print("\n" + red(f"✗ {e}") + "\n")
            return


def get_choice(allow_argv):
    if allow_argv and len(sys.argv) > 1:
        return sys.argv[1].lower()
    try:
        return input(f" {green('Choice')} › ").strip().lower()
    except (KeyboardInterrupt, EOFError):
        print("\nCancelled")
        sys.exit(0)


def main():
    ensure_deps()

    allow_argv = True
    while True:
        print("\n 1 FLASH FASTBOOT ROM\n")
        print(" 2 FLASH FILE IMG\n")
        print(" 3 ADB SIDELOAD\n")
        print(" 4 FLASH ROM PORTS\n")
        print(" 5 SHARE FILES\n")
        print(" 0 Quit\n")

        choice = get_choice(allow_argv)
        allow_argv = False

        if choice == "0":
            sys.exit(0)

        if choice == "1":
            action = flash_fastboot_rom
        elif choice == "2":
            action = flash_file_img
        elif choice == "3":
            action = adb_sideload
        elif choice == "4":
            action = flash_rom_ports
        elif choice == "5":
            action = share_files
        else:
            print(red(f"✗ Invalid choice: {choice}"))
            sys.exit(1)

        try:
            action()
        except Exception as e:
            print("\n" + red(f"✗ {e}") + "\n")
            sys.exit(1)


if __name__ == "__main__":
    main()
