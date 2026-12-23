#!/usr/bin/env bash
# Sky Flasher: menu for FLASH FASTBOOT ROM.
# The ROM folder's flash_all.sh is run as it is, and its output is shown unchanged.

ROM_ROOT="${ROM_ROOT:-/storage/emulated/0}"
SELECTED_FOLDER=""

# Prints ROM folders under ROM_ROOT: a folder that has flash_all.sh and an images folder.
find_rom_folders() {
    find "$ROM_ROOT" -maxdepth 5 -type f -name flash_all.sh 2>/dev/null |
        while IFS= read -r script; do
            folder=${script%/flash_all.sh}
            [ -d "$folder/images" ] && printf '%s\n' "$folder"
        done | sort
}

# Lists the ROM folders with numbers, then reads the number typed by the user.
choose_rom_folder() {
    local -a folders=()
    local i n
    mapfile -t folders < <(find_rom_folders)
    if [ "${#folders[@]}" -eq 0 ]; then
        echo "No ROM folder found. Extract the ROM first."
        return 0
    fi
    for i in "${!folders[@]}"; do
        echo "$((i + 1)) ${folders[$i]}"
    done
    read -r -p "Choose: " n || return 1
    if [[ "$n" =~ ^[0-9]+$ ]] && [ "$n" -ge 1 ] && [ "$n" -le "${#folders[@]}" ]; then
        SELECTED_FOLDER="${folders[$((n - 1))]}"
    else
        echo "Invalid choice."
    fi
    return 0
}

# Waits for a fastboot device, then runs flash_all.sh inside the chosen folder.
run_flash() {
    local folder="$1" fastboot_path
    fastboot_path=$(command -v fastboot) || {
        echo "fastboot not found. Run the install command in README first."
        return 1
    }
    echo "Waiting for fastboot device..."
    until fastboot devices 2>/dev/null | grep -q .; do
        sleep 0.5
    done
    (cd "$folder" && PATH="$(dirname "$fastboot_path"):$PATH" bash flash_all.sh)
    echo "Done. Press Enter to return to the menu."
    read -r _ || true
    return 0
}

# FLASH FASTBOOT ROM menu: 1 chooses the ROM folder, 2 runs the flash.
flash_fastboot_rom() {
    local choice
    SELECTED_FOLDER=""
    while true; do
        echo "1 Choose ROM folder"
        echo "2 Run"
        read -r -p "Choose: " choice || return 1
        case "$choice" in
            1)
                choose_rom_folder || return 1
                ;;
            2)
                if [ -z "$SELECTED_FOLDER" ]; then
                    echo "No ROM folder chosen. Choose ROM folder first."
                else
                    run_flash "$SELECTED_FOLDER"
                    return 0
                fi
                ;;
        esac
    done
}

main_menu() {
    local choice
    while true; do
        echo "1 FLASH FASTBOOT ROM"
        read -r -p "Choose: " choice || exit 0
        if [ "$choice" = "1" ]; then
            flash_fastboot_rom || exit 0
        fi
    done
}

main_menu
