import sys

from sky_flasher.deps import ensure_deps
from sky_flasher.flash import FLASH_SCRIPT, find_roms, run_flash_script, wait_for_device
from sky_flasher.termux import ensure_shared_storage, setup_fastboot


def prompt_rom_choice(candidates):
    for i, path in enumerate(candidates, start=1):
        print(f"\n {i} - {path}")

    while True:
        choice = input("\nEnter your choice: ").strip()
        if choice.isdigit() and 1 <= int(choice) <= len(candidates):
            return candidates[int(choice) - 1]
        print("\nInvalid choice!")


def flash_fastboot_rom():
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

    selected = prompt_rom_choice(candidates)

    print("\nEnsure you're in Fastboot mode\n")
    wait_for_device(fastboot_path)
    run_flash_script(selected / FLASH_SCRIPT, fastboot_path)


def get_choice():
    if len(sys.argv) > 1:
        return sys.argv[1].lower()
    try:
        return input("Choice › ").strip().lower()
    except (KeyboardInterrupt, EOFError):
        print("\nCancelled")
        sys.exit(0)


def main():
    ensure_deps()

    print("\n1 FLASH FASTBOOT ROM")
    print("q Quit\n")

    choice = get_choice()

    if choice in ("q", "quit", "exit"):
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
