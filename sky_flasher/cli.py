import sys

from sky_flasher.deps import ensure_deps
from sky_flasher.flash import FLASH_SCRIPT, find_roms, run_flash_script, wait_for_device
from sky_flasher.termux import ensure_shared_storage, setup_fastboot


def prompt_rom_choice(candidates):
    print()
    for i, path in enumerate(candidates, start=1):
        print(f" {i} {path.name}")
    print(" 0 Back")

    while True:
        choice = input("\nEnter your choice: ").strip()
        if choice == "0":
            return None
        if choice.isdigit() and 1 <= int(choice) <= len(candidates):
            return candidates[int(choice) - 1]
        print("\nInvalid choice!")


def prompt_script_choice():
    print()
    print(f" 1 {FLASH_SCRIPT}")
    print(" 0 Back")

    while True:
        choice = input("\nEnter your choice: ").strip()
        if choice == "0":
            return None
        if choice == "1":
            return FLASH_SCRIPT
        print("\nInvalid choice!")


def flash_fastboot_rom():
    """Returns to the main menu after Back, and also after a flash attempt (success or failure)."""
    fastboot_path = setup_fastboot()

    root = ensure_shared_storage()
    if not root.exists():
        print(f"\n✗ '{root}' does not exist\n")
        raise SystemExit(1)

    candidates = find_roms(root)
    if not candidates:
        print(f"\nNo ROMs found under '{root}'")
        print("\n   Please download or transfer a ROM there.\n")
        raise SystemExit(1)

    while True:
        rom_dir = prompt_rom_choice(candidates)
        if rom_dir is None:
            return

        script = prompt_script_choice()
        if script is not None:
            break

    print("\nEnsure you're in Fastboot mode\n")
    try:
        wait_for_device(fastboot_path)
        run_flash_script(rom_dir / script, fastboot_path)
    except SystemExit:
        pass  # the failure message is already printed; go back to the main menu
    except Exception as e:
        print(f"\n✗ {e}\n")


def get_choice(allow_argv):
    if allow_argv and len(sys.argv) > 1:
        return sys.argv[1].lower()
    try:
        return input("Choice › ").strip().lower()
    except (KeyboardInterrupt, EOFError):
        print("\nCancelled")
        sys.exit(0)


def main():
    ensure_deps()

    allow_argv = True
    while True:
        print("\n1 FLASH FASTBOOT ROM")
        print("0 Quit\n")

        choice = get_choice(allow_argv)
        allow_argv = False

        if choice == "0":
            sys.exit(0)

        if choice != "1":
            print(f"✗ Invalid choice: {choice}")
            sys.exit(1)

        try:
            flash_fastboot_rom()
        except Exception as e:
            print(f"\n✗ {e}\n")
            sys.exit(1)


if __name__ == "__main__":
    main()
